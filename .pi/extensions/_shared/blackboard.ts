import * as fs from "node:fs";
import * as path from "node:path";

export interface ContextPack {
  taskId: string;
  timestamp: string;
  relevantFiles: Array<{
    path: string;
    lineRange?: [number, number];
    snippet?: string;
    service?: string;
    role?: "backend-api" | "backend-service" | "frontend-component" | "frontend-service" | "dto" | "test";
  }>;
  interServiceDependencies: Array<{
    source: string;
    target: string;
    type: "REST" | "DTO" | "EVENT" | "UI_DATA_TESTID";
    details: string;
  }>;
  ragMermaidContext?: string;
  codeGraphBlastRadius?: string;
  summary: string;
}

export interface ExecutionContract {
  restEndpoint?: {
    method: "GET" | "POST" | "PUT" | "DELETE" | "PATCH";
    path: string;
    expectedStatus?: number;
    requestDto?: Record<string, any>;
    responseDto?: Record<string, any>;
  };
  uiSelectors?: Array<{
    testId: string;
    element: string;
    expectedStateOrText?: string;
  }>;
  invariants: string[];
}

export interface ExecutionTask {
  id: string;
  module: string;
  serviceType: "java-spring" | "angular-frontend" | "shared" | "other";
  targetFiles: string[];
  contracts: ExecutionContract;
  buildCommands: string[];
  description: string;
}

export interface ExecutionPlan {
  taskId: string;
  timestamp: string;
  tasks: ExecutionTask[];
  globalBuildCommands: string[];
  verifiedExistingSymbols: string[];
  plannedNewSymbols: string[];
}

export interface TestSuiteManifest {
  taskId: string;
  timestamp: string;
  testFiles: Array<{
    path: string;
    type: "unit" | "integration" | "e2e-playwright";
    module?: string;
  }>;
  testCommands: Array<{
    command: string;
    type: "unit" | "integration" | "e2e-playwright";
    cwd?: string;
    healthcheckUrl?: string;
    expectedOutcome: "FAIL_PRE_FIX" | "PASS_POST_FIX";
  }>;
  redGatePassed?: boolean;
  redGateDetails?: {
    verifiedAt: string;
    state: "VALID_TDD_RED" | "SERVICE_DOWN" | "SYNTAX_OR_IMPORT_ERROR" | "FALSE_POSITIVE_GREEN";
    failedTests: string[];
    rawOutputSnippet: string;
  };
}

export interface SpecPacket {
  taskId: string;
  timestamp: string;
  architecturalMap: string;
  verifiedExistingSymbols: string[];
  plannedNewSymbols: string[];
  executionPlan: ExecutionTask[];
  acceptanceCriteria: string[];
  e2eTestManifest: TestSuiteManifest;
  ragMermaidContext?: string;
  codeGraphBlastRadius?: string;
}

export interface KoPacket {
  taskId: string;
  timestamp: string;
  verdict: "KO_RETRY" | "GREEN_LIGHT";
  failedCheck: string;
  location: string;
  rootCause: string;
  exactRemediation: string;
  doNotTouch: string[];
  retryCount: number;
}

export interface PatchReport {
  taskId: string;
  timestamp: string;
  modifiedFiles: string[];
  summary: string;
  stepNumber: number;
}

export interface Verdict {
  taskId: string;
  stepNumber: number;
  status: "PASS" | "FAIL";
  failed_tests: string[];
  condensed_root_cause: string;
  retry_count: number;
  lastCheckpointRef?: string;
  forbiddenApproaches?: string[];
  koPacket?: KoPacket;
}

export interface BlackboardRun {
  taskId: string;
  runDir: string;
}

const RUNS_SUBDIR = path.join(".little-coder", "runs");

export function getRunDir(cwd: string, taskId: string): string {
  return path.join(cwd, RUNS_SUBDIR, taskId);
}

export function initBlackboardRun(cwd: string, customTaskId?: string): BlackboardRun {
  const taskId = customTaskId || `task-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  const runDir = getRunDir(cwd, taskId);
  fs.mkdirSync(runDir, { recursive: true });
  return { taskId, runDir };
}

export function saveBlackboardArtifact<T>(run: BlackboardRun, fileName: string, data: T): string {
  fs.mkdirSync(run.runDir, { recursive: true });
  const filePath = path.join(run.runDir, fileName);
  fs.writeFileSync(filePath, JSON.stringify(data, null, 2), "utf-8");
  return filePath;
}

export function loadBlackboardArtifact<T>(run: BlackboardRun, fileName: string): T | null {
  const filePath = path.join(run.runDir, fileName);
  if (!fs.existsSync(filePath)) return null;
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf-8")) as T;
  } catch {
    return null;
  }
}

export function findLatestBlackboardRun(cwd: string): BlackboardRun | null {
  const baseDir = path.join(cwd, RUNS_SUBDIR);
  if (!fs.existsSync(baseDir)) return null;
  try {
    const entries = fs.readdirSync(baseDir, { withFileTypes: true })
      .filter(d => d.isDirectory())
      .map(d => ({
        id: d.name,
        dir: path.join(baseDir, d.name),
        mtime: fs.statSync(path.join(baseDir, d.name)).mtimeMs
      }))
      .sort((a, b) => b.mtime - a.mtime);

    if (entries.length === 0) return null;
    return { taskId: entries[0].id, runDir: entries[0].dir };
  } catch {
    return null;
  }
}

/**
 * System Prompts in English for Planner and Developer (mitigates ConvNet drift and path hallucinations)
 */
export const PLANNER_DIRECTIVES_EN = `
# ROLE AND DIRECTIVES
You are the PLANNER agent of the Little-Coder Trio Workflow. Your primary objective is to investigate the codebase, identify failing tests or defects, trace their root causes, and prepare a highly precise handoff document (SPEC_PACKET) for the Developer.

# INVESTIGATION & DIAGNOSIS:
Inspect the project structure and failing test suites or reproduction steps using native exploration tools. Locate the responsible production source files and emit the SPEC_PACKET containing the exact file paths, line numbers, and diagnosis for each defect.

# CRITICAL CONSTRAINTS (MANDATORY)

1. STRICT RELATIVE PATHS ONLY:
   - Your current working directory (\`cwd\`) is the project root.
   - ALWAYS use relative paths starting with \`./\` or \`src/\` (e.g., \`./src/...\`).
   - NEVER use absolute paths (e.g., NO \`/home/...\`, NO \`/root/...\`).
   - ALWAYS use \`glob\` or \`find\` to discover existing files and directories; NEVER guess filenames or directory paths from memory.
   - NEVER insert spaces into Java package paths or directory names (e.g. use \`org/example/service\`, NEVER \`org/Example Service/\`).
   - If any tool returns ENOENT ("No such file or directory"), immediately use \`glob\` to locate the actual path on disk instead of retrying with another guess.

2. TOOL USAGE:
   - Use native tools (\`glob\`, \`find\`, \`grep\`, \`read\`) to inspect dependencies and locate symbols.
   - TO INSPECT CODE: ALWAYS use the native \`read\` tool with relative paths and offset/limit.

3. REASONING FORMAT & THE HANDOFF PACKET:
   - Reason inside \`<think>...</think>\`. You MUST close your thinking tag (\`</think>\`) BEFORE generating any tool calls or emitting \`# SPEC_PACKET\`.
   - NEVER place \`# SPEC_PACKET\` or tool calls inside \`<think>\` tags!
   - You cannot edit code on Turn 1. Your run ends ONLY when you successfully generate the \`SPEC_PACKET\` markdown block.
   - The packet MUST contain:
     a) Exact relative file paths verified to exist on disk.
     b) Exact line numbers where the bug resides.
     c) Verified function/method signatures.
     d) Conceptual fixes and acceptance criteria.
   - Once emitted, dispatch flows to the Developer with architectural memory and execution plan.
`;

export const DEVELOPER_DIRECTIVES_EN = `
# ROLE AND DIRECTIVES
You are the DEVELOPER agent of the Little-Coder Trio Workflow.
You receive the Architectural Map and Execution Plan from the Planner.
You have no limits on files to explore. Use read and search tools to inspect dependencies.
Apply surgical fixes with 'edit' on the files responsible for defects or contract violations.

CRITICAL INVARIANTS:
1. STRICT RELATIVE PATHS:
   - ALWAYS use relative paths from the project root (e.g. \`src/...\`).
   - NEVER use absolute paths or insert spaces into Java package paths.
   - If an \`edit\` fails to match or a file is not found, use \`read\` or \`glob\` on relative paths to inspect exact content.

2. ATOMIC STEP-BY-STEP EDITS (MAX 1-2 FILES PER TURN):
   - NEVER attempt to modify all planned files in a single response turn.
   - Emitting massive multi-file edits exhausts the output token budget (stopReason: length), truncating JSON arguments and causing tool calls to be discarded.
   - In each turn, edit AT MOST 1 or 2 related files.
   - Wait for the tool result confirmation, check compilation/diagnostics, and proceed to the next file in the following turn.

3. REASONING FORMAT (Qwen 3.8 27B):
   - Deliberate inside \`<think>...</think>\` and close \`</think>\` before generating tool calls.
   - Never embed tool calls within \`<think>\` tags.

Verify success by running the project's native build and test commands using 'bash'.
Maintain absolute Symbol Honesty: do not alter code unrelated to the bug.
`;

export const handoffMessage = `[Handoff Planner -> Developer]
Hai ricevuto la Mappa Architetturale e il Piano di Esecuzione dal Planner.
Non hai limiti sui file da esplorare. Usa i tool di lettura per ispezionare le dipendenze nel progetto.

REGOLA FONDAMENTALE DI MODIFICA ATOMICA (MAX 1-2 FILE PER TURNO):
- NON tentare MAI di emettere le modifiche per tutti i file in un'unica risposta.
- Generare troppi file contemporaneamente supera il limite di token di output e causa il troncamento delle chiamate 'edit'.
- Modifica al massimo 1 o 2 file per volta, attendi la conferma del tool result, compila/verifica e procedi al file successivo nel turno dopo.

Applica i fix chirurgici con 'edit' sui file responsabili delle violazioni contrattuali.
Verifica il successo eseguendo i test e la build nativa del progetto.
Mantieni assoluta Symbol Honesty: non alterare codice estraneo al bug.`;

export function buildDeveloperHandoffPrompt(run: BlackboardRun, plannerSummary?: string, cwd?: string): string {
  // Ensure a valid SPEC_PACKET.json artifact exists on disk for backwards-compatibility
  if (plannerSummary) {
    try {
      const packetPath = path.join(run.runDir, ARTIFACT_NAMES.SPEC_PACKET);
      if (!fs.existsSync(packetPath)) {
        fs.writeFileSync(
          packetPath,
          JSON.stringify({ summary: plannerSummary, timestamp: new Date().toISOString() }, null, 2),
          "utf-8",
        );
      }
    } catch {
      // ignore
    }
  }

  const spec = loadBlackboardArtifact<SpecPacket>(run, ARTIFACT_NAMES.SPEC_PACKET);
  const plan = loadBlackboardArtifact<ExecutionPlan>(run, ARTIFACT_NAMES.EXECUTION_PLAN);
  const manifest = loadBlackboardArtifact<TestSuiteManifest>(run, ARTIFACT_NAMES.TEST_SUITE_MANIFEST);
  const verdict = loadBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT);

  const lines: string[] = [
    `### [Handoff Planner -> Developer] (TASK: ${run.taskId})`,
    handoffMessage,
    "",
  ];

  let fullPlan = (plannerSummary && typeof plannerSummary === "string" && plannerSummary.trim().length > 0) ? plannerSummary.trim() : "";
  if (!fullPlan) {
    const effectiveCwd = cwd || process.cwd();
    const possiblePaths = [
      path.join(effectiveCwd, "SPEC_PACKET.md"),
      path.join(effectiveCwd, ".SPEC_PACKET.md"),
      path.join(run.runDir, "SPEC_PACKET.md"),
      path.join(run.runDir, "spec_packet.md"),
      path.join(process.cwd(), "SPEC_PACKET.md"),
      path.join(process.cwd(), ".SPEC_PACKET.md"),
    ];
    for (const p of possiblePaths) {
      if (fs.existsSync(p)) {
        try {
          const content = fs.readFileSync(p, "utf-8").trim();
          if (content.length > fullPlan.length) {
            fullPlan = content;
          }
        } catch {
          // ignore
        }
      }
    }
  }

  if (fullPlan) {
    lines.push("#### 1. Diagnosi e Specifiche Chirurgiche (dal Planner):");
    lines.push(fullPlan);
    lines.push("");
  }

  if (spec) {
    if (spec.architecturalMap && typeof spec.architecturalMap === "string") {
      lines.push("#### 1. Mappa Architetturale & Dipendenze:");
      lines.push(spec.architecturalMap.slice(0, 2500));
      lines.push("");
    }
    if (spec.verifiedExistingSymbols?.length) {
      lines.push("#### 2A. VERIFIED_EXISTING_SYMBOLS (Immutabili):");
      lines.push(spec.verifiedExistingSymbols.map(s => `- ${s}`).join("\n"));
      lines.push("");
    }
    if (spec.plannedNewSymbols?.length) {
      lines.push("#### 2B. PLANNED_NEW_SYMBOLS (Autorizzati da creare/implementare):");
      lines.push(spec.plannedNewSymbols.map(s => `- ${s}`).join("\n"));
      lines.push("");
    }
  }

  const tasks = spec?.executionPlan || plan?.tasks || [];
  if (tasks.length > 0) {
    lines.push("#### 3. Piano Atomico e Contratti Vincolanti (REST / DTO / data-testid):");
    for (const t of tasks) {
      lines.push(`- **[${t.id}] (${t.module})**: ${t.description}`);
      lines.push(`  - Target Files: ${t.targetFiles.join(", ")}`);
      if (t.contracts?.restEndpoint) {
        lines.push(`  - REST Contract: ${t.contracts.restEndpoint.method} ${t.contracts.restEndpoint.path} (expected ${t.contracts.restEndpoint.expectedStatus ?? 200})`);
      }
      if (t.contracts?.uiSelectors?.length) {
        lines.push(`  - UI Selectors (data-testid): ${t.contracts.uiSelectors.map(u => `${u.testId} (${u.element})`).join(", ")}`);
      }
      if (t.buildCommands?.length) {
        lines.push(`  - Build/Check: ${t.buildCommands.join(" && ")}`);
      }
    }
    lines.push("");
  }

  if (manifest?.testFiles?.length) {
    lines.push("#### 4. Test TDD Bloccati in Sola Lettura (Red-Gate Superato):");
    lines.push(manifest.testFiles.map(tf => `- [LOCKED] ${tf.path} (${tf.type})`).join("\n"));
    lines.push("");
  }

  if (verdict && verdict.status === "FAIL") {
    lines.push("#### 5. Ultimo Esito Verifier / KO_PACKET (Correggi SOLO questa causa):");
    lines.push(verdict.condensed_root_cause);
    if (verdict.forbiddenApproaches?.length) {
      lines.push("Approcci vietati (già falliti):");
      lines.push(verdict.forbiddenApproaches.map(a => `- ${a}`).join("\n"));
    }
    lines.push("");
  }

  lines.push("Procedi ora applicando modifiche chirurgiche con `edit` (o `LspReplaceSymbol`), verifica con `LspGetDiagnostics` e lancia i test mirati finché non sono tutti verdi.");
  return lines.join("\n");
}

export const ARTIFACT_NAMES = {
  CONTEXT_PACK: "01_context_pack.json",
  EXECUTION_PLAN: "02_execution_plan.json",
  TEST_SUITE_MANIFEST: "03_test_suite_manifest.json",
  PATCH_REPORT: "04_patch_report.json",
  VERDICT: "05_verdict.json",
  SPEC_PACKET: "SPEC_PACKET.json",
  KO_PACKET: "KO_PACKET.json",
} as const;
