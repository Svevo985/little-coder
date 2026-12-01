import * as path from "node:path";

export type LCPhase = "PLANNER" | "DEVELOPER" | "CODER" | "TESTER" | "CRITIC" | "AUTODIDATTA";

interface GlobalPhaseState {
  activePhase: LCPhase;
  activeTaskId: string | null;
  lockedTestFiles: Set<string>;
  redGatePassed: boolean;
  plannerModel: string | null;
  coderModel: string | null;
  activeModelName: string | null;
  swappedToCoder: boolean;
}

const GLOBAL_KEY = "__littleCoderSessionPhase";
const PHASE_MODEL_EXT_KEY = "__littleCoderPhaseModel";

function getGlobalState(): GlobalPhaseState {
  const g = globalThis as any;
  if (!g[GLOBAL_KEY]) {
    g[GLOBAL_KEY] = {
      activePhase: "PLANNER",
      activeTaskId: null,
      lockedTestFiles: new Set<string>(),
      redGatePassed: false,
      plannerModel: process.env.LITTLE_CODER_PLAN_MODEL || null,
      coderModel: process.env.LITTLE_CODER_ACTION_MODEL || null,
      activeModelName: null,
      swappedToCoder: false,
    };
  }
  return g[GLOBAL_KEY];
}

export function getActivePhase(): LCPhase {
  return getGlobalState().activePhase;
}

export function setActivePhase(phase: LCPhase): void {
  getGlobalState().activePhase = phase;
}

export function isImplementationOrVerifyPhase(phase: LCPhase = getActivePhase()): boolean {
  return phase === "DEVELOPER" || phase === "CODER" || phase === "TESTER" || phase === "CRITIC";
}

export function getActiveTaskId(): string | null {
  return getGlobalState().activeTaskId;
}

export function setActiveTaskId(id: string | null): void {
  getGlobalState().activeTaskId = id;
}

function stripProviderPrefix(ref: string | null | undefined): string | null {
  if (!ref || typeof ref !== "string") return null;
  const trimmed = ref.trim();
  if (!trimmed) return null;
  const slash = trimmed.indexOf("/");
  return slash > 0 ? trimmed.slice(slash + 1) : trimmed;
}

/**
 * Resolves Planner & Coder models from:
 * 1. Explicit session phase state
 * 2. phase-model extension global state (/plan-model, /action-model, models.json)
 * 3. Environment variables (LITTLE_CODER_PLAN_MODEL, LITTLE_CODER_ACTION_MODEL)
 */
export function getPhaseModelsConfig(): { plannerModel: string | null; coderModel: string | null; swappedToCoder: boolean } {
  const g = globalThis as any;
  const st = getGlobalState();
  const extState = g[PHASE_MODEL_EXT_KEY] || {};

  const rawPlanner =
    st.plannerModel ||
    extState.planModel ||
    process.env.LITTLE_CODER_PLAN_MODEL ||
    null;

  const rawCoder =
    st.coderModel ||
    extState.actionModel ||
    process.env.LITTLE_CODER_ACTION_MODEL ||
    null;

  return {
    plannerModel: stripProviderPrefix(rawPlanner),
    coderModel: stripProviderPrefix(rawCoder),
    swappedToCoder: st.swappedToCoder,
  };
}

export function setPhaseModelsConfig(plannerModel?: string | null, coderModel?: string | null): void {
  const st = getGlobalState();
  if (plannerModel !== undefined) st.plannerModel = plannerModel;
  if (coderModel !== undefined) st.coderModel = coderModel;
}

export function markSwappedToCoder(swapped: boolean, activeModel?: string | null): void {
  const st = getGlobalState();
  st.swappedToCoder = swapped;
  if (activeModel !== undefined) st.activeModelName = activeModel;
}

export function resetSessionPhaseState(): void {
  const st = getGlobalState();
  st.activePhase = "PLANNER";
  st.activeTaskId = null;
  st.lockedTestFiles.clear();
  st.redGatePassed = false;
  st.swappedToCoder = false;
}

export function setLockedTestFiles(files: string[]): void {
  const state = getGlobalState();
  state.lockedTestFiles.clear();
  for (const f of files) {
    state.lockedTestFiles.add(path.resolve(f));
  }
}

export function addLockedTestFile(filePath: string): void {
  getGlobalState().lockedTestFiles.add(path.resolve(filePath));
}

export function getLockedTestFiles(): string[] {
  return Array.from(getGlobalState().lockedTestFiles);
}

export function isLockedTestFile(filePath: string): boolean {
  const resolved = path.resolve(filePath);
  return getGlobalState().lockedTestFiles.has(resolved);
}

export function setRedGateStatus(passed: boolean): void {
  getGlobalState().redGatePassed = passed;
}

export function isRedGatePassed(): boolean {
  return getGlobalState().redGatePassed;
}

export function isTestPath(filePath: string): boolean {
  const norm = filePath.replace(/\\/g, "/").toLowerCase();
  const base = path.basename(norm);
  return (
    norm.includes("/src/test/") ||
    norm.includes("/test/") ||
    norm.includes("/tests/") ||
    norm.includes("/__tests__/") ||
    norm.includes("/e2e/") ||
    norm.includes("/playwright/") ||
    base.endsWith(".spec.ts") ||
    base.endsWith(".test.ts") ||
    base.endsWith(".spec.js") ||
    base.endsWith(".test.js") ||
    base.endsWith(".spec.mjs") ||
    base.endsWith(".test.mjs") ||
    base.endsWith("test.java") ||
    base.endsWith("tests.java") ||
    base.endsWith("it.java") ||
    (base.startsWith("test_") && base.endsWith(".py")) ||
    base.endsWith("_test.py")
  );
}

export function isBlackboardOrMetaPath(filePath: string): boolean {
  const norm = filePath.replace(/\\/g, "/").toLowerCase();
  const base = path.basename(norm);
  return (
    norm.includes("/.little-coder/") ||
    norm.includes("/logs/") ||
    base === "master_skill.md" ||
    base === "llm_guide.md" ||
    base === "little_coder_master_skills.md" ||
    base === "project_guidelines.md" ||
    base === "little_coder_memory.md" ||
    base === "spec_packet.md" ||
    base === ".spec_packet.md" ||
    base.includes("spec_packet") ||
    base === "repo_map.md"
  );
}

export function isAppSourcePath(filePath: string): boolean {
  if (isTestPath(filePath) || isBlackboardOrMetaPath(filePath)) {
    return false;
  }
  const norm = filePath.replace(/\\/g, "/").toLowerCase();
  const ext = path.extname(norm);
  const codeExts = new Set([
    ".java", ".kt", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
    ".py", ".go", ".rs", ".cs", ".cpp", ".c", ".h",
    ".html", ".scss", ".sass", ".css", ".sql",
    ".xml", ".yml", ".yaml", ".properties", ".json", ".gradle"
  ]);
  return (
    norm.includes("/src/main/") ||
    norm.includes("/src/app/") ||
    norm.includes("/bin/") ||
    norm.includes("/tools/") ||
    norm.includes("/server/") ||
    norm.includes("/backend/") ||
    norm.includes("/frontend/") ||
    codeExts.has(ext)
  );
}

/**
 * Validates whether writing or editing `filePath` is permitted in the active phase.
 */
export function checkPhaseWritePermission(filePath: string): { allowed: boolean; reason?: string } {
  const phase = getActivePhase();
  const resolved = path.resolve(filePath);

  if (isBlackboardOrMetaPath(resolved)) {
    return { allowed: true };
  }

  if (phase === "PLANNER") {
    if (isAppSourcePath(resolved)) {
      return {
        allowed: false,
        reason:
          `🛑 [BLOCCO PLANNER TDD]: Il file sorgente applicativo '${path.basename(filePath)}' è in SOLA LETTURA durante la fase PLANNER.\n` +
          `VIETATO ritentare 'edit' o 'write' su file applicativi finché sei in PLANNER (il runtime lo bloccherà sempre e dopo 4 blocchi la sessione si arresta).\n` +
          `Per sbloccare la fase CODER scegli UNO di questi due passaggi:\n` +
          `1. Flusso TDD completo: scrivi/aggiorna i test (es. tests/**, src/test/**, *.spec.*, *.test.*) e invoca 'CommitPlannerSpecAndRedGate'.\n` +
          `2. Handoff diretto senza Red-Gate: usa 'write' per creare 'SPEC_PACKET.md' (con file verificati, causa radice e piano di fix) oppure rispondi con '# SPEC_PACKET' senza chiamare 'edit' in questo turno.`,
      };
    }
    return { allowed: true };
  }

  if (isImplementationOrVerifyPhase(phase)) {
    // MOTIVAZIONE ARCHITETTURALE (Sblocco scrittura test per coverage Sonar):
    // Se un test è stato esplicitamente inserito in 'lockedTestFiles' dal Planner durante il Red-Gate TDD,
    // viene mantenuto rigidamente in sola lettura per impedire al Coder di indebolire le asserzioni contrattuali.
    // Tuttavia, per task di Test Coverage (es. obiettivo 80% Sonar), il Coder DEVE poter creare nuovi file di test
    // o arricchire test suite non sigillate. Rimuoviamo il blocco incondizionato su qualsiasi 'isTestPath'
    // consentendo la scrittura se il file non appartiene all'elenco dei test vincolati del Red-Gate.
    if (isLockedTestFile(resolved)) {
      return {
        allowed: false,
        reason:
          `🔒 [LOCK TEST TDD IMMUTABILE]: Il file di test '${path.basename(filePath)}' è stato sigillato dal Planner nel Red-Gate ed è bloccato in sola lettura durante la fase ${phase}.\n` +
          `VIETATO modificare le asserzioni o i selettori di questo test specifico per farlo passare! Correggi esclusivamente il codice applicativo (src/main/**).`,
      };
    }
    return { allowed: true };
  }

  return { allowed: true };
}
