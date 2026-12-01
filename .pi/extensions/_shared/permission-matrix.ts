// permission-matrix.ts - Matrice Permessi Least-Privilege per Ruolo e Profilo Subagent

export type LCPhase = "PLANNER" | "CODER" | "TESTER" | "CRITIC" | "GENERAL";
export type SubagentProfile = "explorer" | "investigator" | "analyst" | "security" | "doc" | "general";

/**
 * Matrice degli strumenti autorizzati per profilo subagent (Least Privilege).
 * Nessun subagent ha accesso a strumenti distruttivi (write/edit/bash arbitrario).
 */
export const SUBAGENT_PROFILE_MATRIX: Record<SubagentProfile, readonly string[]> = {
  // Explorer: Analisi architetturale, dipendenze e call-graph (sola lettura)
  explorer: ["read", "find", "grep", "glob", "CodeGraphBlastRadius", "SearchKbRag"],

  // Investigator: Ricerca mirata di bug, tracing log e consultazione web (sola lettura)
  investigator: ["read", "find", "grep", "glob", "LspFindSymbolAndRefs", "BrowserNavigate", "BrowserSnapshot", "BrowserExtract", "BrowserErrors"],

  // Analyst: Analisi della suite di test, regressioni e report (sola lettura + test mirati)
  analyst: ["read", "find", "grep", "glob", "RunTargetedTestsCondensed"],

  // Security: Audit di sicurezza su configurazioni, segreti e permessi
  security: ["read", "find", "grep", "glob"],

  // Doc: Documentazione, specifiche e contratti OpenAPI (RAG)
  doc: ["read", "find", "grep", "glob", "SearchKbRag"],

  // General: Profilo standard di fallback (read + browse + evidenze)
  general: [
    "read", "find", "grep", "glob", "webfetch", "websearch",
    "BrowserNavigate", "BrowserExtract", "EvidenceAdd", "EvidenceList", "EvidenceGet"
  ],
};

/**
 * Matrice degli strumenti e permessi per ruolo primario della sessione.
 */
export const ROLE_PERMISSION_MATRIX: Record<LCPhase, {
  readonly allowedTools: readonly string[];
  readonly writePermission: "none" | "test_only" | "app_only" | "full";
  readonly description: string;
}> = {
  PLANNER: {
    allowedTools: [
      "read", "find", "grep", "glob", "write",
      "CodeGraphBlastRadius", "SearchKbRag", "CommitPlannerSpecAndRedGate", "dispatch",
      "BrowserNavigate", "BrowserExtract", "BrowserScreenshot"
    ],
    writePermission: "test_only",
    description: "Pianificazione e specifica TDD. Scrittura autorizzata ESCLUSIVAMENTE su test e Blackboard.",
  },
  CODER: {
    allowedTools: [
      "read", "find", "grep", "glob", "edit", "write", "bash",
      "LspFindSymbolAndRefs", "LspReplaceSymbol", "LspGetDiagnostics", "RunTargetedTestsCondensed"
    ],
    writePermission: "app_only",
    description: "Sviluppo chirurgico. Scrittura autorizzata sul codice applicativo; bloccata sui test del Red-Gate.",
  },
  TESTER: {
    allowedTools: [
      "read", "find", "grep", "glob", "bash", "RunTargetedTestsCondensed",
      "BrowserNavigate", "BrowserClick", "BrowserType", "BrowserSelect", "BrowserScroll",
      "BrowserExtract", "BrowserBack", "BrowserScreenshot", "BrowserErrors"
    ],
    writePermission: "none",
    description: "Esecuzione test E2E e verifica funzionale. Nessuna modifica al codice.",
  },
  CRITIC: {
    allowedTools: [
      "read", "find", "grep", "glob", "RunTargetedTestsCondensed",
      "BrowserErrors", "BrowserScreenshot", "CommitCriticVerdict"
    ],
    writePermission: "none",
    description: "Revisione finale e approvazione. Sola lettura.",
  },
  GENERAL: {
    allowedTools: ["read", "find", "grep", "glob", "edit", "write", "bash"],
    writePermission: "full",
    description: "Fase generica standard.",
  },
};

export function getProfileAllowedTools(profile: SubagentProfile | string): string[] {
  const p = profile.toLowerCase() as SubagentProfile;
  return Array.from(SUBAGENT_PROFILE_MATRIX[p] || SUBAGENT_PROFILE_MATRIX.general);
}

export function getRoleAllowedTools(phase: LCPhase | string): string[] {
  const p = phase.toUpperCase() as LCPhase;
  return Array.from(ROLE_PERMISSION_MATRIX[p]?.allowedTools || ROLE_PERMISSION_MATRIX.GENERAL.allowedTools);
}

export function isTestPath(filePath: string): boolean {
  const lower = filePath.toLowerCase().replace(/\\/g, "/");
  return (
    lower.includes("src/test/") ||
    lower.includes("tests/") ||
    lower.includes("/test/") ||
    lower.endsWith(".test.ts") ||
    lower.endsWith(".spec.ts") ||
    lower.endsWith(".test.js") ||
    lower.endsWith(".spec.js") ||
    lower.endsWith("_test.py") ||
    lower.endsWith("test_.py") ||
    lower.includes("e2e/") ||
    lower.includes("playwright/")
  );
}

export function isBlackboardOrMetaPath(filePath: string): boolean {
  const lower = filePath.toLowerCase().replace(/\\/g, "/");
  return (
    lower.includes(".little-coder/") ||
    lower.includes(".pi/") ||
    lower.endsWith(".md")
  );
}

/**
 * Verifica se la scrittura o modifica su un percorso è autorizzata per la fase attiva.
 */
export function isPathPermittedForRole(
  phase: LCPhase | string,
  filePath: string,
  isWriteOrEdit: boolean,
  lockedFiles: string[] = []
): { permitted: boolean; reason?: string } {
  if (!isWriteOrEdit) {
    return { permitted: true };
  }

  const p = phase.toUpperCase() as LCPhase;
  const normalizedPath = filePath.replace(/\\/g, "/");

  // Invariante Red-Gate: se il file è nell'elenco di quelli sigillati, NESSUN ruolo può modificarlo
  if (lockedFiles.some((f) => normalizedPath.endsWith(f.replace(/\\/g, "/")))) {
    return {
      permitted: false,
      reason: `🛑 [RED-GATE GUARD]: Il file di test '${filePath}' è sigillato nel TestSuiteManifest e non può essere modificato.`,
    };
  }

  if (p === "PLANNER") {
    // Il Planner può scrivere solo su test o documentazione/blackboard
    if (isTestPath(filePath) || isBlackboardOrMetaPath(filePath)) {
      return { permitted: true };
    }
    return {
      permitted: false,
      reason: `🛑 [PLANNER GUARD]: Nella fase PLANNER è vietato modificare sorgenti applicativi ('${filePath}'). Autorizzati solo test e Blackboard.`,
    };
  }

  if (p === "CRITIC" || p === "TESTER") {
    return {
      permitted: false,
      reason: `🛑 [${p} GUARD]: Il ruolo ${p} opera in sola lettura. Modifiche a file non permesse.`,
    };
  }

  return { permitted: true };
}
