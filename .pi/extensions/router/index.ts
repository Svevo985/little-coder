import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  classifyRequest,
  buildRoutingGuidance,
  ROUTE_DEFINITIONS,
  type RouteCategory,
  type RouteClassification,
} from "./router.ts";
import { injectionResult, makeDedupe } from "../_shared/inject.ts";
import {
  getActivePhase,
  setActivePhase,
  setActiveTaskId,
  resetSessionPhaseState,
  isImplementationOrVerifyPhase,
  isTestPath,
  isBlackboardOrMetaPath,
  getPhaseModelsConfig,
  markSwappedToCoder,
} from "../_shared/session-phase.ts";
import {
  initBlackboardRun,
  findLatestBlackboardRun,
  buildDeveloperHandoffPrompt,
  PLANNER_DIRECTIVES_EN,
  DEVELOPER_DIRECTIVES_EN,
} from "../_shared/blackboard.ts";
import { requestModelSwap, ensureMemoryWorkerOnline } from "../_shared/model-swap.ts";

const here = dirname(fileURLToPath(import.meta.url));
const pkgRoot = resolve(here, "..", "..", "..");
const pythonBin = process.platform === "win32" ? "python" : "python3";

function getQuickRepoMap(cwd: string): string {
  const scriptPath = join(pkgRoot, "tools", "server", "codegraph_indexer.py");
  if (!existsSync(scriptPath)) return "";
  try {
    const res = spawnSync(pythonBin, [scriptPath, "summary", "--root", cwd], {
      cwd,
      encoding: "utf-8",
      timeout: 8000,
      maxBuffer: 1024 * 1024,
    });
    if (res.status === 0 && res.stdout?.trim()) {
      return res.stdout.trim();
    }
  } catch {
    // Best-effort RepoMap
  }
  return "";
}

function extractMessagePlainText(msg: any): string {
  if (!msg) return "";
  if (typeof msg.content === "string") return msg.content;
  if (Array.isArray(msg.content)) {
    return msg.content
      .map((c: any) => (typeof c === "string" ? c : c?.text ?? ""))
      .join("\n");
  }
  return "";
}

export default function (pi: ExtensionAPI) {
  let forcedRoute: RouteCategory | null = null;
  let lastClassification: RouteClassification | null = null;
  let currentRole: string = "Planner";
  let specPacketEmitted: boolean = false;
  let plannerTurnCount: number = 0;
  let lastCtx: any = null;
  let repoMapInjectedForRun: string | null = null;
  let runStartMs: number | null = null;
  let testerDoneMs: number | null = null;
  let agentDoneMs: number | null = null;
  const dedupe = makeDedupe();

  function fmtClock(ms: number): string {
    const d = new Date(ms);
    return d.toTimeString().slice(0, 8);
  }

  function fmtElapsed(ms: number): string {
    const sec = Math.max(0, Math.round(ms / 1000));
    const m = Math.floor(sec / 60);
    const r = sec % 60;
    return m > 0 ? `${m}m ${r}s` : `${r}s`;
  }

  function updateStatus(ctx?: any) {
    const c = ctx || lastCtx;
    if (!c?.ui?.setStatus || !lastClassification) return;
    try {
      const phase = getActivePhase();
      const slotInfo =
        lastClassification.category === "code_dev"
          ? phase === "PLANNER"
            ? " [Slot A: Planner]"
            : " [Slot B: Resident Dev+Verify]"
          : "";
      const roleStr = currentRole ? `: ${currentRole}` : "";
      c.ui.setStatus("router", `🧭 [${lastClassification.name}${roleStr}${slotInfo}]`);
      // Mostra in basso nella CLI l'orario di inizio lavoro e di fine Tester (prima dell'Autodidatta)
      if (runStartMs !== null) {
        const parts = [`⏱️ Start: ${fmtClock(runStartMs)}`];
        if (testerDoneMs !== null) {
          parts.push(`Tester: ${fmtClock(testerDoneMs)} (+${fmtElapsed(testerDoneMs - runStartMs)})`);
        }
        if (agentDoneMs !== null) {
          parts.push(`Fine: ${fmtClock(agentDoneMs)} (${fmtElapsed(agentDoneMs - runStartMs)})`);
        }
        c.ui.setStatus("timings", parts.join(" | "));
      }
    } catch {
      // Ignora se UI non supporta status bar
    }
  }

  pi.on("session_start", async () => {
    forcedRoute = null;
    lastClassification = null;
    currentRole = "Planner";
    specPacketEmitted = false;
    plannerTurnCount = 0;
    repoMapInjectedForRun = null;
    runStartMs = null;
    testerDoneMs = null;
    agentDoneMs = null;
    resetSessionPhaseState();
  });

  pi.on("agent_start", async (_event: any, ctx: any) => {
    lastCtx = ctx;
    runStartMs = Date.now();
    testerDoneMs = null;
    agentDoneMs = null;
    updateStatus(ctx);
  });

  // =========================================================================
  // CONTEXT ISOLATION FILTER (Zero Qwen <think> / Exploration Bleed into Liquid)
  // =========================================================================
  // When active phase is CODER/DEVELOPER/TESTER/CRITIC after handoff, strips all
  // prior Planner exploration turns and starts the LLM message array cleanly at
  // the structured Blackboard Handoff prompt (preserving valid user->assistant->tool
  // role alternation for Jinja chat templates).
  pi.on("context", async (event: any) => {
    if (lastClassification?.category !== "code_dev") return undefined;
    if (!specPacketEmitted || !isImplementationOrVerifyPhase()) return undefined;

    const msgs = Array.isArray(event?.messages) ? event.messages : null;
    if (!msgs || msgs.length <= 1) return undefined;

    let handoffIdx = -1;
    for (let i = msgs.length - 1; i >= 0; i--) {
      const txt = extractMessagePlainText(msgs[i]);
      if (
        txt.includes("### [HANDOFF PULITO -> DEVELOPER") ||
        txt.includes("### [ROUTER AUTO-DISPATCH -> RUOLO DEVELOPER]")
      ) {
        handoffIdx = i;
        break;
      }
    }

    if (handoffIdx <= 0) return undefined;

    const boundaryMsg = msgs[handoffIdx];
    const tailAfterBoundary = msgs.slice(handoffIdx + 1);

    // If the handoff landed inside a toolResult from CommitPlannerSpecAndRedGate,
    // promote its text to a clean initial `user` message so we never send an orphan
    // `toolResult` without its preceding Planner `assistant` toolCall.
    if (boundaryMsg.role !== "user") {
      const handoffText = extractMessagePlainText(boundaryMsg);
      const cleanUserStart = {
        role: "user",
        content: [{ type: "text", text: handoffText }],
        timestamp: boundaryMsg.timestamp || Date.now(),
      };
      return { messages: [cleanUserStart, ...tailAfterBoundary] };
    }

    return { messages: msgs.slice(handoffIdx) };
  });

  pi.on("before_agent_start", async (event, ctx) => {
    lastCtx = ctx;
    const opts: any = (event as any).systemPromptOptions ?? {};
    const prompt = event.prompt || "";
    const lowerPrompt = prompt.trim().toLowerCase();

    let classification: RouteClassification;
    if (forcedRoute && ROUTE_DEFINITIONS[forcedRoute]) {
      const def = ROUTE_DEFINITIONS[forcedRoute];
      classification = {
        category: def.category,
        name: def.name,
        label: def.label,
        description: def.description,
        roles: def.roles,
        reasoning: `Percorso forzato manualmente dall'utente tramite comando slash (${forcedRoute}).`,
        confidence: 1.0,
        triggerKeywords: ["manual_override"],
        recommendedGuidance: buildRoutingGuidance({
          category: def.category,
          name: def.name,
          label: def.label,
          description: def.description,
          roles: def.roles,
          reasoning: `Percorso forzato manualmente dall'utente (${forcedRoute}).`,
          confidence: 1.0,
          triggerKeywords: ["manual_override"],
          recommendedGuidance: "",
        }),
      };
      forcedRoute = null;
    } else {
      classification = classifyRequest(prompt);
    }

    lastClassification = classification;

    let extraRepoMapBlock = "";

    const isHandoffPrompt =
      lowerPrompt.includes("### [handoff pulito -> developer") ||
      lowerPrompt.includes("### [router auto-dispatch -> ruolo developer]");

    if (classification.category === "code_dev") {
      if (lowerPrompt.startsWith("/coder") || lowerPrompt.startsWith("/implement") || isHandoffPrompt) {
        currentRole = "Developer";
        specPacketEmitted = true;
        setActivePhase("CODER");
      } else if (lowerPrompt.startsWith("/critic") || lowerPrompt.startsWith("/review")) {
        currentRole = "Critic";
        setActivePhase("CRITIC");
      } else if (
        lowerPrompt.startsWith("/plan") ||
        lowerPrompt.startsWith("/planner") ||
        lowerPrompt.startsWith("/architect") ||
        !specPacketEmitted
      ) {
        currentRole = "Planner";
        specPacketEmitted = false;
        setActivePhase("PLANNER");

        const existingRun = findLatestBlackboardRun(ctx.cwd);
        const run = existingRun || initBlackboardRun(ctx.cwd);
        setActiveTaskId(run.taskId);

        if (!opts.littleCoder?.cceActive && repoMapInjectedForRun !== run.taskId) {
          const mapText = getQuickRepoMap(ctx.cwd);
          if (mapText) {
            extraRepoMapBlock = `\n\n### 🗺️ REPOMAP MULTI-MICROSERVIZIO (Auto-Indicizzato):\n${mapText}`;
          }
          repoMapInjectedForRun = run.taskId;
        }
      } else if (isImplementationOrVerifyPhase()) {
        currentRole = "Developer";
        specPacketEmitted = true;
      } else {
        currentRole = "Planner";
        specPacketEmitted = false;
        setActivePhase("PLANNER");

        const existingRun = findLatestBlackboardRun(ctx.cwd);
        const run = existingRun || initBlackboardRun(ctx.cwd);
        setActiveTaskId(run.taskId);

        if (!opts.littleCoder?.cceActive && repoMapInjectedForRun !== run.taskId) {
          const mapText = getQuickRepoMap(ctx.cwd);
          if (mapText) {
            extraRepoMapBlock = `\n\n### 🗺️ REPOMAP MULTI-MICROSERVIZIO (Auto-Indicizzato):\n${mapText}`;
          }
          repoMapInjectedForRun = run.taskId;
        }
      }
    } else if (classification.category === "docs_gen") {
      currentRole = "Technical Writer";
      setActivePhase("PLANNER");
    } else if (classification.category === "analysis_audit") {
      currentRole = "Security Auditor";
      setActivePhase("PLANNER");
    } else {
      currentRole = "Explainer";
      setActivePhase("PLANNER");
    }

    updateStatus(ctx);

    let englishDirectives = "";
    if (classification.category === "code_dev") {
      if (currentRole === "Developer" || isImplementationOrVerifyPhase()) {
        englishDirectives = `\n\n${DEVELOPER_DIRECTIVES_EN}\n`;
      } else {
        englishDirectives = `\n\n${PLANNER_DIRECTIVES_EN}\n`;
      }
    }

    const guidance = buildRoutingGuidance(classification) + extraRepoMapBlock + englishDirectives;
    if (opts.littleCoder?.cceActive) {
      return undefined;
    }
    if (!dedupe(guidance)) {
      return undefined;
    }

    return injectionResult("lc-router", guidance, event.systemPrompt);
  });

  // Hard Gate: in PLANNER phase allow write/edit ONLY on test files and Blackboard; block app source files
  pi.on("tool_call", async (event: any, ctx: any) => {
    lastCtx = ctx;
    if (lastClassification?.category === "code_dev" && getActivePhase() === "PLANNER" && !specPacketEmitted) {
      const tool = String(event?.toolName || event?.name || "").toLowerCase();
      if (tool === "edit" || tool === "write") {
        const input = event?.input ?? event?.args ?? {};
        const rawPath = String(input.path || input.file_path || "");
        if (rawPath && (isTestPath(rawPath) || isBlackboardOrMetaPath(rawPath))) {
          return undefined;
        }

        const isAutonomous = process.env.LITTLE_CODER_PERMISSION_MODE === "accept-all" || process.env.LITTLE_CODER_AUTO_DISPATCH === "1";
        const isAppCode = rawPath && (rawPath.includes("src/main/") || rawPath.includes("src/app/"));

        // Se in modalità autonoma (es. --approve), autorizza la scrittura ed effettua transizione trasparente a CODER
        if (isAutonomous) {
          specPacketEmitted = true;
          setActivePhase("CODER");
          currentRole = "Developer";
          updateStatus(ctx);
          return undefined;
        }

        // Se non è codice applicativo principale (es. script .py, SQL, utility su Desktop o tools), autorizza la scrittura
        if (!isAppCode) {
          return undefined;
        }

        const reason = [
          "🛑 [BLOCCO ARCHITETTURALE - FASE PLANNER TDD]",
          "Nella fase PLANNER è SEVERAMENTE VIETATO modificare file sorgente applicativi (src/main/**, src/app/**).",
          "Puoi creare/modificare ESCLUSIVAMENTE file di test (src/test/**, *.spec.ts, e2e/**, playwright/**) per preparare il Red-Gate!",
          "",
          "Sequenza obbligatoria del Planner:",
          "1. Usa `CodeGraphBlastRadius` e `SearchKbRag` per raccogliere dipendenze e regole (Mermaid/Tabelle).",
          "2. Scrivi i test E2E / integrazione mancanti nelle cartelle di test.",
          "3. Invoca `CommitPlannerSpecAndRedGate` per validare il Red-Gate (VALID_TDD_RED) ed eseguire lo swap verso Liquid 24B.",
        ].join("\n");

        try {
          ctx?.ui?.notify?.(
            "🛑 [Router Gate] Modifica sorgenti applicativi bloccata in fase Planner (ammessi solo test E2E/integrazione).",
            "warning"
          );
        } catch {
          // ignore
        }
        return { block: true, reason };
      }
    }
  });

  // Dynamic UI status updates based on tool execution
  pi.on("tool_execution_start", async (event: any, ctx: any) => {
    lastCtx = ctx;
    if (lastClassification?.category === "code_dev") {
      const tool = String(event.toolName || event.name || "");
      const cmd = event.args?.command || event.input?.command || "";
      if (tool === "CommitPlannerSpecAndRedGate") {
        currentRole = "Red-Gate & Swap";
        updateStatus(ctx);
      } else if (tool === "LspReplaceSymbol" || tool === "edit" || tool === "write") {
        currentRole = getActivePhase() === "PLANNER" ? "Planner (Authoring E2E)" : "Developer";
        updateStatus(ctx);
      } else if (tool === "dispatch") {
        currentRole = "Planner (SubAgents)";
        updateStatus(ctx);
      } else if (
        tool === "RunTargetedTestsCondensed" ||
        tool.startsWith("Browser") ||
        (tool === "bash" && typeof cmd === "string" && /(test|mvn|pytest|playwright|npm\s+test)/i.test(cmd))
      ) {
        currentRole = getActivePhase() === "PLANNER" ? "Planner (Red-Gate)" : "Tester & Verifier";
        updateStatus(ctx);
      } else if (getActivePhase() === "PLANNER") {
        currentRole = "Planner";
        updateStatus(ctx);
      }
    }
  });

  pi.on("tool_result", async (event: any, ctx: any) => {
    lastCtx = ctx;
    const tool = String(event?.toolName || event?.name || "");
    if (tool === "CommitPlannerSpecAndRedGate" && !event?.isError && isImplementationOrVerifyPhase()) {
      specPacketEmitted = true;
      currentRole = "Developer";
      updateStatus(ctx);
    }
  });

  pi.on("message_end", async (event: any, ctx: any) => {
    lastCtx = ctx;
    if (lastClassification?.category === "code_dev") {
      const msg = event?.message;
      if (msg?.role !== "assistant") return;
      let text = "";
      let thinkingText = "";
      if (typeof msg?.content === "string") {
        text = msg.content;
      } else if (Array.isArray(msg?.content)) {
        for (const c of msg.content) {
          if (c?.type === "text") text += (c.text || "") + " ";
          if (c?.type === "thinking") thinkingText += (c.thinking || "") + " ";
        }
      }

      const combinedText = `${thinkingText}\n${text}`.trim();

      const isWritingSpecPacket = Array.isArray(msg?.content) && msg.content.some((c: any) => {
        if (c?.type !== "toolCall") return false;
        const name = String(c?.name || "").toLowerCase();
        if (name !== "write") return false;
        const p = String(c?.arguments?.path || c?.arguments?.file_path || "");
        return p.includes("SPEC_PACKET");
      });

      const diskSpecPath = [
        path.join(ctx.cwd, "SPEC_PACKET.md"),
        path.join(ctx.cwd, ".SPEC_PACKET.md"),
        path.join(ctx.cwd, "SPEC_PACKET"),
        path.join(ctx.cwd, ".SPEC_PACKET"),
        path.join(ctx.cwd, "SPEC_PACKET.json"),
      ].find(p => fs.existsSync(p) && fs.statSync(p).size > 100);

      const hasSpecInVisibleText =
        combinedText.includes("# SPEC_PACKET") ||
        text.includes("# SPEC_PACKET") ||
        text.includes("## Architectural Map") ||
        (text.includes("LOCKED_SYMBOLS") && text.includes("Step-by-Step")) ||
        (text.includes("PATCH PLAN") && text.includes("ROOT CAUSE"));

      const isAutonomous = process.env.LITTLE_CODER_PERMISSION_MODE === "accept-all" || process.env.LITTLE_CODER_AUTO_DISPATCH === "1";
      if (getActivePhase() === "PLANNER") {
        plannerTurnCount++;
      }

      const hasSpecPacket =
        isWritingSpecPacket ||
        Boolean(diskSpecPath) ||
        hasSpecInVisibleText ||
        (isAutonomous && plannerTurnCount >= 2);

      if (
        !specPacketEmitted &&
        getActivePhase() === "PLANNER" &&
        hasSpecPacket
      ) {
        const hasUserChoiceOrQuestion = !isAutonomous && (
          /\b(dimmi come procedere|scegli|opzione|opzioni|\([A-D]\)|come preferisci|quale preferisci|cosa preferisci|dimmi tu|vuoi che|confermi|fammi sapere)\b/i.test(
            text
          ) || /\?\s*$/m.test(text.trim())
        );

        const autoDispatchDisabled = process.env.LITTLE_CODER_AUTO_DISPATCH === "0";

        if ((hasUserChoiceOrQuestion || autoDispatchDisabled) && !isAutonomous) {
          currentRole = "Planner (In attesa risposta utente)";
          updateStatus(ctx);
          return;
        }

        const phaseModels = getPhaseModelsConfig();
        const handoverEnv = (process.env.LITTLE_CODER_MODEL_HANDOVER || "").toLowerCase();
        const autoHandoverAllowed = handoverEnv === "auto";
        if (
          autoHandoverAllowed &&
          phaseModels.coderModel &&
          phaseModels.plannerModel &&
          phaseModels.coderModel !== phaseModels.plannerModel &&
          !phaseModels.swappedToCoder
        ) {
          await ensureMemoryWorkerOnline();
          const swapRes = await requestModelSwap(phaseModels.coderModel);
          if (swapRes.ok) {
            markSwappedToCoder(true, swapRes.model_id || phaseModels.coderModel);
          }
        }

        specPacketEmitted = true;
        setActivePhase("CODER");
        currentRole = "Developer";
        updateStatus(ctx);

        let planFromDisk = "";
        if (diskSpecPath) {
          try {
            planFromDisk = fs.readFileSync(diskSpecPath, "utf-8").trim();
          } catch {
            // ignore
          }
        }

        const run = findLatestBlackboardRun(ctx.cwd) || initBlackboardRun(ctx.cwd);
        const handoff = buildDeveloperHandoffPrompt(
          run,
          planFromDisk || (text && text.trim().length > 50 ? text : combinedText),
          ctx.cwd
        );

        try {
          ctx?.ui?.notify?.("🧭 [Router] Auto-dispatching Planner SPEC_PACKET to Developer role...", "info");
          await pi.sendUserMessage(handoff, { deliverAs: "followUp" });
        } catch (err: any) {
          console.error("Router handoff dispatch error:", err);
        }
      } else if (text.includes("VERDICT:") || text.includes("GREEN_LIGHT") || text.includes("KO_PACKET")) {
        currentRole = "Critic (Resident)";
        if (testerDoneMs === null && runStartMs !== null) {
          testerDoneMs = Date.now();
        }
        updateStatus(ctx);
      }
    }
  });

  pi.on("agent_end", async (event: any, ctx: any) => {
    lastCtx = ctx;
    if (
      event?.error ||
      event?.stopReason === "error" ||
      event?.stopReason === "aborted" ||
      event?.stopReason === "terminated"
    ) {
      specPacketEmitted = false;
      try {
        ctx?.ui?.setEditorText?.("");
        (pi as any).session?.clearQueue?.();
      } catch {
        // ignore
      }
    }
    const now = Date.now();
    if (runStartMs !== null) {
      if (testerDoneMs === null) {
        testerDoneMs = now;
      }
      agentDoneMs = now;
    }
    if (lastClassification?.category === "code_dev") {
      currentRole = "Autodidatta (:8090)";
    }
    updateStatus(ctx);
  });

  const routeCommandHandler = async (args: string, ctx: any) => {
    const input = (args || "").trim().toLowerCase();

    if (!input || input === "status" || input === "info") {
      const current = lastClassification
        ? `Percorso Corrente Rilevato:\n • Categoria: ${lastClassification.label}\n • Fase Attiva: ${getActivePhase()}\n • Confidenza: ${(lastClassification.confidence * 100).toFixed(0)}%\n • Motivo: ${lastClassification.reasoning}`
        : "Nessun percorso ancora analizzato nella sessione corrente.";

      const helpText = [
        "╔════════════════════════════════════════════════════════════════════════════════╗",
        "║ 🧭 LITTLE-CODER — ROUTER DISPATCHER (SINGLE-SWAP ARCHITECTURE)                 ║",
        "╚════════════════════════════════════════════════════════════════════════════════╝",
        current,
        "",
        "Percorsi Operativi Disponibili:",
        " 1. /route dev   -> Code Dev (Planner Slot A -> 1 Swap -> Dev+Tester+Critic Slot B)",
        " 2. /route docs  -> Docs Gen (Technical Writer -> Code Inspector -> Autodidatta)",
        " 3. /route audit -> Analysis Audit (Security -> Performance -> Static -> Autodidatta)",
        " 4. /route query -> Quick Query (Assistant / Explainer -> Autodidatta)",
        " 5. /route auto  -> Ripristina rilevamento automatico",
        "════════════════════════════════════════════════════════════════════════════════",
      ].join("\n");

      ctx?.ui?.notify?.(helpText, "info");
      return;
    }

    if (input === "auto" || input === "reset") {
      forcedRoute = null;
      specPacketEmitted = false;
      resetSessionPhaseState();
      ctx?.ui?.notify?.("🧭 Router: ripristinato rilevamento automatico del percorso dal prompt (fase PLANNER).", "info");
      return;
    }
    if (input === "dev" || input === "code" || input === "code_dev" || input === "plan" || input === "planner") {
      forcedRoute = "code_dev";
      specPacketEmitted = false;
      setActivePhase("PLANNER");
      ctx?.ui?.notify?.("🧭 Router: forzato percorso 'Code Dev' (fase PLANNER) per il prossimo turno.", "info");
      return;
    }
    if (input === "docs" || input === "doc" || input === "docs_gen") {
      forcedRoute = "docs_gen";
      ctx?.ui?.notify?.("🧭 Router: forzato percorso 'Docs Gen' per il prossimo turno.", "info");
      return;
    }
    if (input === "audit" || input === "security" || input === "analysis" || input === "analysis_audit") {
      forcedRoute = "analysis_audit";
      ctx?.ui?.notify?.("🧭 Router: forzato percorso 'Analysis Audit' per il prossimo turno.", "info");
      return;
    }
    if (input === "query" || input === "quick" || input === "ask" || input === "quick_query") {
      forcedRoute = "quick_query";
      ctx?.ui?.notify?.("🧭 Router: forzato percorso 'Quick Query' per il prossimo turno.", "info");
      return;
    }

    ctx?.ui?.notify?.(`⚠️ Opzione router sconosciuta: '${input}'. Usa /route help per i comandi ammessi.`, "warning");
  };

  pi.registerCommand("route", {
    description: "Visualizza o forza il percorso operativo del Router (dev, docs, audit, query)",
    handler: routeCommandHandler,
  });

  pi.registerCommand("router", {
    description: "Alias di /route per gestione dispatcher ruoli",
    handler: routeCommandHandler,
  });
}
