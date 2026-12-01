import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "@sinclair/typebox";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  getActivePhase,
  setActivePhase,
  setActiveTaskId,
  setLockedTestFiles,
  setRedGateStatus,
  isRedGatePassed,
  getPhaseModelsConfig,
  markSwappedToCoder,
  checkPhaseWritePermission,
} from "../_shared/session-phase.ts";
import {
  initBlackboardRun,
  findLatestBlackboardRun,
  saveBlackboardArtifact,
  loadBlackboardArtifact,
  buildDeveloperHandoffPrompt,
  ARTIFACT_NAMES,
  type SpecPacket,
  type ExecutionPlan,
  type TestSuiteManifest,
  type Verdict,
} from "../_shared/blackboard.ts";
import { runRedGate, condenseLogVia8090 } from "../_shared/red-gate-runner.ts";
import { requestModelSwap, ensureMemoryWorkerOnline } from "../_shared/model-swap.ts";
import { createShadowCheckpoint } from "../_shared/shadow-checkpoints.ts";
import { injectionResult, makeDedupe } from "../_shared/inject.ts";
import { renderOrderedArsenalGuidance } from "./arsenal-registry.ts";

const here = dirname(fileURLToPath(import.meta.url));
const pkgRoot = resolve(here, "..", "..", "..");
const pythonBin = process.platform === "win32" ? "python" : "python3";

function runPythonScript(scriptName: string, args: string[], cwd: string): { ok: boolean; output: string } {
  const scriptPath = join(pkgRoot, "tools", "server", scriptName);
  if (!fs.existsSync(scriptPath)) {
    return { ok: false, output: `Script non trovato: ${scriptPath}` };
  }
  const res = spawnSync(pythonBin, [scriptPath, ...args], {
    cwd,
    encoding: "utf-8",
    timeout: 45000,
    maxBuffer: 4 * 1024 * 1024,
  });
  const out = `${res.stdout || ""}\n${res.stderr || ""}`.trim();
  return { ok: res.status === 0, output: out || "(nessun output)" };
}

function resolveRagDbPath(cwd: string): string {
  if (process.env.LITTLE_CODER_RAG_DB && fs.existsSync(process.env.LITTLE_CODER_RAG_DB)) {
    return process.env.LITTLE_CODER_RAG_DB;
  }
  const localDb = join(cwd, ".little-coder", "rag_index.db");
  if (fs.existsSync(localDb)) return localDb;

  const home = os.homedir();
  const globalDb = join(home, ".config", "little-coder", "rag_index.db");
  if (fs.existsSync(globalDb)) return globalDb;

  const registryPath = join(home, ".config", "little-coder", "rag_registry.json");
  if (fs.existsSync(registryPath)) {
    try {
      const reg = JSON.parse(fs.readFileSync(registryPath, "utf-8"));
      if (typeof reg?.db_path === "string" && fs.existsSync(reg.db_path)) {
        return reg.db_path;
      }
    } catch {
      // ignore
    }
  }
  return globalDb;
}

export default function (pi: ExtensionAPI) {
  const dedupe = makeDedupe();

  // Inject ordered role arsenal guidance before each agent turn
  pi.on("before_agent_start", async (event) => {
    const opts: any = (event as any).systemPromptOptions ?? {};
    if (opts.littleCoder?.cceActive) return undefined;
    const phase = getActivePhase();
    const block = renderOrderedArsenalGuidance(phase);
    if (!dedupe(`${phase}:${block}`)) return undefined;
    return injectionResult("lc-role-arsenal", block, event.systemPrompt);
  });

  // =========================================================================
  // FILA PLANNER (Qwen 27B)
  // =========================================================================

  // Step 1: CodeGraphBlastRadius
  pi.registerTool({
    name: "CodeGraphBlastRadius",
    label: "1. CodeGraph Blast Radius",
    description:
      "[PLANNER STEP 1] Interroga il grafo dipendenze multi-microservizio (Java Spring Boot + Angular) per ottenere file, controller REST, DTO e componenti impattati da un simbolo o endpoint.",
    parameters: Type.Object({
      target: Type.String({
        description: "Nome classe, metodo, servizio Angular o path endpoint REST (es. '/api/interventi' o 'InterventoService')",
      }),
      depth: Type.Optional(Type.Number({ description: "Profondità attraversamento grafo (default: 2)" })),
    }),
    async execute(_id, { target, depth }, _signal, _onUpdate, ctx) {
      const d = String(depth ?? 2);
      const res = runPythonScript(
        "serena_lsp_bridge.py",
        ["route", "--intent", "blast_radius", "--root", ctx.cwd, "--target", target, "--depth", d],
        ctx.cwd
      );
      if (res.ok) {
        return { content: [{ type: "text", text: res.output }], details: {}, isError: false };
      }
      const fb = runPythonScript(
        "codegraph_indexer.py",
        ["query", "--root", ctx.cwd, "--target", target, "--depth", d],
        ctx.cwd
      );
      return {
        content: [{ type: "text", text: fb.output }],
        details: {},
        isError: !fb.ok,
      };
    },
  });

  // Step 2: SearchKbRag (con post-processing Mermaid / Tabelle su :8090)
  pi.registerTool({
    name: "SearchKbRag",
    label: "2. Search KB RAG (Mermaid/Table)",
    description:
      "[PLANNER STEP 2] Interroga la Knowledge Base locale (PDF, Word/MarkItDown, specifiche, linee guida) sintetizzando i flussi in diagrammi Mermaid o le regole/DTO in tabelle Markdown tramite :8090.",
    parameters: Type.Object({
      query: Type.String({ description: "Domanda tecnica, codice flusso (es. RFX01), tabella o requisito di business" }),
      module: Type.Optional(Type.String({ description: "Filtro microservizio (es. ms-intervento, frontend, all)" })),
      formatMode: Type.Optional(
        Type.Union([Type.Literal("auto"), Type.Literal("mermaid"), Type.Literal("table"), Type.Literal("raw")], {
          description: "Formato sintesi: 'auto' (default), 'mermaid' per flussi, 'table' per regole/DTO, 'raw' per testo grezzo",
        })
      ),
      limit: Type.Optional(Type.Number({ description: "Numero massimo di chunk (default: 4)" })),
    }),
    async execute(_id, { query, module, formatMode, limit }, _signal, _onUpdate, ctx) {
      const dbPath = resolveRagDbPath(ctx.cwd);
      const args = [
        "query",
        "--db",
        dbPath,
        query,
        "--module",
        module || "all",
        "--format-mode",
        formatMode || "auto",
        "--limit",
        String(limit ?? 4),
      ];
      const res = runPythonScript("rag_engine.py", args, ctx.cwd);
      return {
        content: [{ type: "text", text: res.output }],
        details: {},
        isError: !res.ok,
      };
    },
  });

  // Step 5: CommitPlannerSpecAndRedGate (TDD Red-Gate + Single VRAM Swap + Handoff)
  pi.registerTool({
    name: "CommitPlannerSpecAndRedGate",
    label: "5. Commit Spec & TDD Red-Gate",
    description:
      "[PLANNER STEP 5] Salva SPEC_PACKET e TestSuiteManifest nella Blackboard, esegue il Red-Gate a 3 stati sui test E2E/integrazione e, se il test fallisce per motivi funzionali (VALID_TDD_RED), blocca i test in sola lettura ed esegue il singolo hot-swap verso Liquid 24B.",
    parameters: Type.Object({
      architecturalMap: Type.String({ description: "Mappa architetturale verificata e flussi impattati" }),
      verifiedExistingSymbols: Type.Array(Type.String(), {
        description: "Firme/classi/DTO esistenti verificati su disco (immutabili)",
      }),
      plannedNewSymbols: Type.Array(Type.String(), {
        description: "Nuovi metodi, endpoint o campi DTO che il Developer è autorizzato a creare",
      }),
      tasks: Type.Array(
        Type.Object({
          id: Type.String(),
          module: Type.String(),
          serviceType: Type.Union([
            Type.Literal("java-spring"),
            Type.Literal("angular-frontend"),
            Type.Literal("shared"),
            Type.Literal("other"),
          ]),
          targetFiles: Type.Array(Type.String()),
          description: Type.String(),
          buildCommands: Type.Array(Type.String()),
          restMethod: Type.Optional(Type.String()),
          restPath: Type.Optional(Type.String()),
          uiTestIds: Type.Optional(Type.Array(Type.String())),
        })
      ),
      testFiles: Type.Array(
        Type.Object({
          path: Type.String(),
          type: Type.Union([Type.Literal("unit"), Type.Literal("integration"), Type.Literal("e2e-playwright")]),
          module: Type.Optional(Type.String()),
        })
      ),
      testCommands: Type.Array(
        Type.Object({
          command: Type.String(),
          type: Type.Union([Type.Literal("unit"), Type.Literal("integration"), Type.Literal("e2e-playwright")]),
          cwd: Type.Optional(Type.String()),
          healthcheckUrl: Type.Optional(Type.String({ description: "URL opzionale da verificare prima del test E2E" })),
        })
      ),
      acceptanceCriteria: Type.Array(Type.String()),
    }),
    async execute(_id, params, _signal, _onUpdate, ctx) {
      const run = findLatestBlackboardRun(ctx.cwd) || initBlackboardRun(ctx.cwd);
      setActiveTaskId(run.taskId);

      if (isRedGatePassed()) {
        return {
          content: [
            {
              type: "text",
              text: `ℹ️ [RED-GATE GIÀ ATTIVO]: Lo spec packet e il red-gate risultano già validati ed eseguiti per il task '${run.taskId}'. La fase attiva è CODER/DEVELOPER. Puoi procedere direttamente con le modifiche e le verifiche dei test.`,
            },
          ],
          details: { taskId: run.taskId, alreadyActive: true },
        };
      }

      const executionTasks = params.tasks.map((t) => ({
        id: t.id,
        module: t.module,
        serviceType: t.serviceType,
        targetFiles: t.targetFiles,
        description: t.description,
        buildCommands: t.buildCommands,
        contracts: {
          restEndpoint:
            t.restMethod && t.restPath
              ? { method: t.restMethod.toUpperCase() as any, path: t.restPath }
              : undefined,
          uiSelectors: (t.uiTestIds || []).map((tid) => ({ testId: tid, element: tid })),
          invariants: params.acceptanceCriteria,
        },
      }));

      const manifest: TestSuiteManifest = {
        taskId: run.taskId,
        timestamp: new Date().toISOString(),
        testFiles: params.testFiles,
        testCommands: params.testCommands.map((tc) => ({
          ...tc,
          expectedOutcome: "FAIL_PRE_FIX" as const,
        })),
      };

      // Execute 3-state Red-Gate BEFORE allowing transition to Developer
      const gate = await runRedGate(manifest, ctx.cwd);
      manifest.redGatePassed = gate.passed;
      manifest.redGateDetails = {
        verifiedAt: new Date().toISOString(),
        state: gate.state,
        failedTests: gate.failedTests,
        rawOutputSnippet: gate.rawOutput.slice(-1500),
      };

      saveBlackboardArtifact(run, ARTIFACT_NAMES.TEST_SUITE_MANIFEST, manifest);

      if (!gate.passed) {
        return {
          content: [
            {
              type: "text",
              text: `${gate.reason}\n\nDettaglio esecuzione Red-Gate:\n${gate.rawOutput.slice(-2000)}`,
            },
          ],
          details: { gate },
          isError: true,
        };
      }

      // Red-Gate PASSED (VALID_TDD_RED)! Persist SPEC_PACKET and ExecutionPlan
      const specPacket: SpecPacket = {
        taskId: run.taskId,
        timestamp: new Date().toISOString(),
        architecturalMap: params.architecturalMap,
        verifiedExistingSymbols: params.verifiedExistingSymbols,
        plannedNewSymbols: params.plannedNewSymbols,
        executionPlan: executionTasks,
        acceptanceCriteria: params.acceptanceCriteria,
        e2eTestManifest: manifest,
      };

      const execPlan: ExecutionPlan = {
        taskId: run.taskId,
        timestamp: specPacket.timestamp,
        tasks: executionTasks,
        globalBuildCommands: Array.from(new Set(executionTasks.flatMap((t) => t.buildCommands))),
        verifiedExistingSymbols: params.verifiedExistingSymbols,
        plannedNewSymbols: params.plannedNewSymbols,
      };

      saveBlackboardArtifact(run, ARTIFACT_NAMES.SPEC_PACKET, specPacket);
      saveBlackboardArtifact(run, ARTIFACT_NAMES.EXECUTION_PLAN, execPlan);

      // Lock all test files in READ-ONLY mode for Developer/Tester phases
      setLockedTestFiles(params.testFiles.map((tf) => path.resolve(ctx.cwd, tf.path)));
      setRedGateStatus(true);

      // Create initial shadow Git checkpoint before Developer touches anything
      const ckptHash = await createShadowCheckpoint(ctx.cwd, run.taskId, 0);
      if (ckptHash) {
        saveBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT, {
          taskId: run.taskId,
          stepNumber: 0,
          status: "FAIL",
          failed_tests: gate.failedTests,
          condensed_root_cause: "Stato iniziale RED pre-implementazione.",
          retry_count: 0,
          lastCheckpointRef: ckptHash,
        });
      }

      // Wake up auxiliary worker (:8090) if configured
      await ensureMemoryWorkerOnline();

      // Single VRAM Swap: Planner Model -> Coder Model (only if auto-handover is explicitly requested)
      const phaseModels = getPhaseModelsConfig();
      const handoverEnv = (process.env.LITTLE_CODER_MODEL_HANDOVER || "").toLowerCase();
      const autoHandoverAllowed = handoverEnv === "auto";
      let swapSummary = "Modello singolo mantenuto in VRAM (nessuno swap richiesto).";
      if (
        autoHandoverAllowed &&
        phaseModels.coderModel &&
        phaseModels.plannerModel &&
        phaseModels.coderModel !== phaseModels.plannerModel &&
        !phaseModels.swappedToCoder
      ) {
        const swapRes = await requestModelSwap(phaseModels.coderModel);
        if (swapRes.ok) {
          markSwappedToCoder(true, swapRes.model_id || phaseModels.coderModel);
          swapSummary = `Single VRAM Swap completato su :${swapRes.port} -> ${swapRes.model_id || phaseModels.coderModel}`;
        } else {
          swapSummary = `Avviso swap modello (${swapRes.error}) — proseguo con il modello attualmente attivo.`;
        }
      }

      // Transition active phase to CODER (Developer + Verifier resident)
      setActivePhase("CODER");
      const handoffPrompt = buildDeveloperHandoffPrompt(run, undefined, ctx.cwd);

      return {
        content: [
          {
            type: "text",
            text: [
              `✅ RED-GATE SUPERATO (${gate.state}) — Task ID: ${run.taskId}`,
              `🔒 Test bloccati in sola lettura: ${params.testFiles.map((t) => t.path).join(", ")}`,
              `🔄 ${swapSummary}`,
              "",
              handoffPrompt,
            ].join("\n"),
          },
        ],
        details: { taskId: run.taskId, swapped: true },
      };
    },
  });

  // =========================================================================
  // FILA DEVELOPER & TESTER (Liquid 24B residente in VRAM)
  // =========================================================================

  // Developer Step 1: LspFindSymbolAndRefs
  pi.registerTool({
    name: "LspFindSymbolAndRefs",
    label: "1. LSP Find Symbol & Refs",
    description:
      "[DEVELOPER STEP 1] Individua la definizione esatta (file:riga) e tutti i riferimenti di una classe, metodo o servizio Java/TypeScript.",
    parameters: Type.Object({
      symbol: Type.String({ description: "Nome esatto della classe, metodo, interfaccia o componente" }),
      fileHint: Type.Optional(Type.String({ description: "Percorso opzionale per restringere la ricerca" })),
    }),
    async execute(_id, { symbol, fileHint }, _signal, _onUpdate, ctx) {
      const args = ["find-symbol", "--root", ctx.cwd, "--symbol", symbol];
      if (fileHint) args.push("--file", fileHint);
      const res = runPythonScript("serena_lsp_bridge.py", args, ctx.cwd);
      if (res.ok) {
        return { content: [{ type: "text", text: res.output }], details: {}, isError: false };
      }
      const fb = runPythonScript("lsp_ast_bridge.py", args, ctx.cwd);
      return {
        content: [{ type: "text", text: fb.output }],
        details: {},
        isError: !fb.ok,
      };
    },
  });

  // Developer Step 2: DbInspectSchema (Read-Only)
  pi.registerTool({
    name: "DbInspectSchema",
    label: "2. DB Inspect Schema (Read-Only)",
    description:
      "[DEVELOPER STEP 2] Ispeziona in sola lettura lo schema delle tabelle DB (colonne, tipi, nullable, FK) da DDL SQL ed Entity JPA prima di modificare query o mapping.",
    parameters: Type.Object({
      table: Type.Optional(Type.String({ description: "Nome tabella (es. TB_INTERVENTI) o vuoto per elencare le tabelle note" })),
    }),
    async execute(_id, { table }, _signal, _onUpdate, ctx) {
      const args = ["db-schema", "--root", ctx.cwd];
      if (table) args.push("--table", table);
      const res = runPythonScript("serena_lsp_bridge.py", args, ctx.cwd);
      if (res.ok) {
        return { content: [{ type: "text", text: res.output }], details: {}, isError: false };
      }
      const fb = runPythonScript("lsp_ast_bridge.py", args, ctx.cwd);
      return {
        content: [{ type: "text", text: fb.output }],
        details: {},
        isError: !fb.ok,
      };
    },
  });

  // Developer Step 3: LspReplaceSymbol
  pi.registerTool({
    name: "LspReplaceSymbol",
    label: "3. LSP Replace Symbol Body",
    description:
      "[DEVELOPER STEP 3] Sostituisce in modo chirurgico e sintatticamente sicuro il corpo di un metodo/funzione Java o TypeScript (rispettando i lock sui test).",
    parameters: Type.Object({
      filePath: Type.String({ description: "Percorso del file sorgente applicativo" }),
      symbolName: Type.String({ description: "Nome del metodo o funzione da sostituire" }),
      newCode: Type.String({ description: "Nuova implementazione completa del metodo/funzione (inclusa firma)" }),
    }),
    async execute(_id, { filePath, symbolName, newCode }, _signal, _onUpdate, ctx) {
      const absPath = path.resolve(ctx.cwd, filePath);
      const perm = checkPhaseWritePermission(absPath);
      if (!perm.allowed) {
        return {
          content: [{ type: "text", text: perm.reason || "Scrittura non consentita in questa fase." }],
          details: {},
          isError: true,
        };
      }
      const tmpFile = path.join(os.tmpdir(), `lc_sym_${Date.now()}_${Math.random().toString(36).slice(2, 6)}.txt`);
      try {
        fs.writeFileSync(tmpFile, newCode, "utf-8");
        const repArgs = ["replace-symbol", "--root", ctx.cwd, "--file", absPath, "--symbol", symbolName, "--body-file", tmpFile];
        const res = runPythonScript("serena_lsp_bridge.py", repArgs, ctx.cwd);
        if (res.ok) {
          return { content: [{ type: "text", text: res.output }], details: {}, isError: false };
        }
        const fb = runPythonScript("lsp_ast_bridge.py", repArgs, ctx.cwd);
        return {
          content: [{ type: "text", text: fb.output }],
          details: {},
          isError: !fb.ok,
        };
      } finally {
        try {
          fs.unlinkSync(tmpFile);
        } catch {
          // ignore
        }
      }
    },
  });

  // Developer Step 4: LspGetDiagnostics
  pi.registerTool({
    name: "LspGetDiagnostics",
    label: "4. LSP Get Diagnostics",
    description:
      "[DEVELOPER STEP 4] Esegue diagnostica istantanea di compilazione e tipi (tsc --noEmit / mvn test-compile) sul modulo del file modificato.",
    parameters: Type.Object({
      filePath: Type.String({ description: "Percorso del file modificato da verificare" }),
    }),
    async execute(_id, { filePath }, _signal, _onUpdate, ctx) {
      const absPath = path.resolve(ctx.cwd, filePath);
      const diagArgs = ["diagnostics", "--root", ctx.cwd, "--file", absPath];
      const res = runPythonScript("serena_lsp_bridge.py", diagArgs, ctx.cwd);
      if (res.ok) {
        return { content: [{ type: "text", text: res.output }], details: {}, isError: false };
      }
      const fb = runPythonScript("lsp_ast_bridge.py", diagArgs, ctx.cwd);
      return {
        content: [{ type: "text", text: fb.output }],
        details: {},
        isError: !fb.ok,
      };
    },
  });

  // Tester/Verifier Step 1: RunTargetedTestsCondensed
  pi.registerTool({
    name: "RunTargetedTestsCondensed",
    label: "1. Run Tests (Condensed :8090)",
    description:
      "[TESTER STEP 1] Esegue i test unitari, di integrazione o Playwright E2E (dal manifest o comando specifico). In caso di fallimento, condensa automaticamente stack trace verbosi tramite Qwen 2B (:8090) in max 20 righe.",
    parameters: Type.Object({
      command: Type.Optional(
        Type.String({ description: "Comando test specifico (se omesso, esegue tutti i test di 03_test_suite_manifest.json)" })
      ),
      cwd: Type.Optional(Type.String({ description: "Directory di esecuzione opzionale" })),
    }),
    async execute(_id, { command, cwd: subCwd }, signal, _onUpdate, ctx) {
      const run = findLatestBlackboardRun(ctx.cwd);
      const manifest = run ? loadBlackboardArtifact<TestSuiteManifest>(run, ARTIFACT_NAMES.TEST_SUITE_MANIFEST) : null;

      const commandsToRun: Array<{ command: string; cwd?: string }> = command
        ? [{ command, cwd: subCwd }]
        : manifest?.testCommands || [];

      if (commandsToRun.length === 0) {
        return {
          content: [{ type: "text", text: "Errore: nessun comando di test specificato né trovato in 03_test_suite_manifest.json." }],
          details: {},
          isError: true,
        };
      }

      const failedCmds: string[] = [];
      let rawLogs = "";

      for (const tc of commandsToRun) {
        const execDir = tc.cwd ? path.resolve(ctx.cwd, tc.cwd) : ctx.cwd;
        const proc = spawnSync(tc.command, {
          cwd: execDir,
          shell: true,
          encoding: "utf-8",
          timeout: 120000,
          maxBuffer: 10 * 1024 * 1024,
        });
        const out = `${proc.stdout || ""}\n${proc.stderr || ""}`;
        rawLogs += `\n=== CMD: ${tc.command} (exit=${proc.status}) ===\n${out}`;
        if (proc.status !== 0) {
          failedCmds.push(tc.command);
        }
      }

      if (failedCmds.length === 0) {
        if (run) {
          const prev = loadBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT);
          const nextStep = (prev?.stepNumber || 0) + 1;
          const greenCkpt = await createShadowCheckpoint(ctx.cwd, run.taskId, nextStep);
          saveBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT, {
            taskId: run.taskId,
            stepNumber: nextStep,
            status: "PASS",
            failed_tests: [],
            condensed_root_cause: "Tutti i test sono passati con successo (GREEN).",
            retry_count: prev?.retry_count || 0,
            lastCheckpointRef: greenCkpt || prev?.lastCheckpointRef,
          });
        }
        return {
          content: [
            {
              type: "text",
              text: `✅ VERDICT: GREEN_LIGHT — Tutti i test sono passati (${commandsToRun.map((c) => c.command).join(", ")}).`,
            },
          ],
          details: { passed: true },
        };
      }

      const condensed = await condenseLogVia8090(rawLogs, signal);
      if (run) {
        const prev = loadBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT);
        saveBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT, {
          taskId: run.taskId,
          stepNumber: (prev?.stepNumber || 0) + 1,
          status: "FAIL",
          failed_tests: failedCmds,
          condensed_root_cause: condensed,
          retry_count: (prev?.retry_count || 0) + 1,
          lastCheckpointRef: prev?.lastCheckpointRef,
          forbiddenApproaches: prev?.forbiddenApproaches,
        });
      }

      return {
        content: [
          {
            type: "text",
            text: [
              `🔴 VERDICT: KO_RETRY — Test falliti: ${failedCmds.join(", ")}`,
              `--- Diagnosi Condensata (:8090) ---`,
              condensed,
            ].join("\n"),
          },
        ],
        details: { passed: false, failedCmds },
        isError: true,
      };
    },
  });
}
