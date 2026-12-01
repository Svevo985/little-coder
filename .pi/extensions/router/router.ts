/**
 * ============================================================================
 * ROUTER DISPATCHER & ROLE ORCHESTRATION ENGINE PER LITTLE-CODER
 * ============================================================================
 *
 * ARCHITETTURA SINGLE-SWAP VRAM (AMD MI50 32GB):
 * - Slot A (:8085, Qwen 3.8 27B): Planner/Architect -> CodeGraph + RAG Mermaid
 *   + Autoring Test E2E/Integrazione + Validazione Red-Gate (VALID_TDD_RED).
 * - Transizione Atomica: 1 solo hot-swap (:8082) + reset completo contesto.
 * - Slot B (:8085, Liquid LFM2.5 24B residente): Developer + Tester E2E + Critic
 *   iterano con KV-cache calda senza mai scaricare il modello dalla VRAM.
 * - Slot C (:8090, Qwen 3.5 2B always-on): RAG Mermaid/Table Synthesizer,
 *   Log Condenser L1 e Autodidatta post-task.
 * ============================================================================
 */

export type RouteCategory = "code_dev" | "docs_gen" | "analysis_audit" | "quick_query";

export interface RouteRole {
  name: string;
  title: string;
  order: number;
  description: string;
  keyResponsibilities: string[];
  mandatoryRules: string[];
}

export interface RouteDefinition {
  category: RouteCategory;
  name: string;
  label: string;
  description: string;
  roles: RouteRole[];
}

export interface RouteClassification {
  category: RouteCategory;
  name: string;
  label: string;
  description: string;
  roles: RouteRole[];
  reasoning: string;
  confidence: number;
  triggerKeywords: string[];
  recommendedGuidance: string;
}

export const ROUTE_DEFINITIONS: Record<RouteCategory, RouteDefinition> = {
  code_dev: {
    category: "code_dev",
    name: "Code Dev",
    label: "Code Dev (Single-Swap TDD: Planner Slot A -> Resident Dev+Verify Slot B)",
    description: "Progettazione TDD con test E2E nel Planner, Red-Gate a 3 stati, singolo swap VRAM e sviluppo+verifica residenti.",
    roles: [
      {
        name: "Planner",
        title: "Planner / Architetto TDD (Slot A — Qwen 27B)",
        order: 1,
        description: "Mappa dipendenze con CodeGraph e RAG (Mermaid/Tabelle), scrive i test E2E/integrazione e supera il Red-Gate.",
        keyResponsibilities: [
          "Step 1: Interrogare `CodeGraphBlastRadius` per mappare controller REST Java, DTO, Service e componenti/servizi Angular impattati.",
          "Step 2: Interrogare `SearchKbRag` (sintesi Mermaid/Tabelle via :8090) per regole di business, tracciati e linee guida.",
          "Step 3: Verificare firme reali su disco (`read`) distinguendo `VERIFIED_EXISTING_SYMBOLS` (immutabili) da `PLANNED_NEW_SYMBOLS` (da creare).",
          "Step 4: Scrivere/aggiornare i test E2E Playwright o di integrazione nelle sole cartelle di test (`src/test/**`, `*.spec.ts`, `e2e/**`).",
          "Step 5: Invocare `CommitPlannerSpecAndRedGate` per validare lo stato `VALID_TDD_RED`, bloccare i test in sola lettura ed eseguire il singolo swap verso Liquid 24B.",
        ],
        mandatoryRules: [
          "HARD RULE: SEVERAMENTE VIETATO modificare sorgenti applicativi (`src/main/**`, `src/app/**`) in fase Planner; consentita la scrittura ESCLUSIVA nei path di test.",
          "INVARIANTE PLANNER-FIRST: Anche su ordini imperativi diretti, attivarsi sempre come PLANNER al primo turno.",
          "Contratto Selettori/API: Dichiarare esplicitamente `data-testid`, path REST e DTO usati nei test E2E.",
          "PERCORSI RELATIVI & ZERO SPAZI: Usare SEMPRE percorsi relativi (`src/...`). Usare `glob`/`find` prima di leggere. MAI indovinare nomi né inserire spazi nei package Java.",
          "FORMATO RAGIONAMENTO QWEN: Ragionare dentro `<think>...</think>` e chiudere SEMPRE `</think>` prima di invocare i tool o emettere il piano.",
        ],
      },
      {
        name: "Developer",
        title: "Developer / Coder Chirurgico (Slot B — Liquid 24B Residente)",
        order: 2,
        description: "Implementa i `PLANNED_NEW_SYMBOLS` e i fix usando strumenti IDE (LSP/AST/DB Schema) senza mai alterare i test bloccati.",
        keyResponsibilities: [
          "Step 1-2: Usare `LspFindSymbolAndRefs` e `DbInspectSchema` (read-only) prima di toccare codice o query.",
          "Step 3: Applicare modifiche chirurgiche con `LspReplaceSymbol` o `edit` (10-30 righe per blocco) sui soli file applicativi.",
          "Step 4: Verificare sintassi e tipi con `LspGetDiagnostics` subito dopo ogni modifica.",
          "Protocollo KO_PACKET: in caso di rifiuto, correggere SOLO la `ROOT_CAUSE` a `LOCATION` senza toccare il codice già funzionante.",
        ],
        mandatoryRules: [
          "LOCK TEST TDD: I file di test generati/validati dal Planner sono IMMUTABILI in sola lettura.",
          "Stone Rule: VIETATO riscrivere interi file da capo; usare `LspReplaceSymbol` o `edit` mirato.",
          "Regola Anti-No-Op: `oldText !== newText` obbligatorio.",
          "Zero Placeholders: vietati `// TODO`, `// ... rest of code` o blocchi catch vuoti.",
        ],
      },
      {
        name: "Tester",
        title: "Tester E2E & Contract Isolation (Slot B — Liquid 24B Residente)",
        order: 3,
        description: "Esegue test unitari, integrazione ed E2E con condensazione log automatica via :8090 senza scaricare Liquid dalla VRAM.",
        keyResponsibilities: [
          "Lanciare `RunTargetedTestsCondensed` per eseguire la suite di `03_test_suite_manifest.json`.",
          "Eseguire collaudo browser headless (`BrowserNavigate`, `BrowserExtract`, `BrowserErrors`) verificando `data-testid` e assenza di errori console/XHR >= 400.",
          "Isolare chirurgicamente eventuali anomalie tra DOM Angular, DTO JSON, controller/service Spring Boot o query DB.",
        ],
        mandatoryRules: [
          "Restare residente su Slot B (nessuno swap verso Qwen durante i cicli di fix).",
          "Verificare zero errori console e zero eccezioni HTTP non gestite.",
        ],
      },
      {
        name: "Critic",
        title: "Critic / Quality Gate Finale (Slot B — Liquid 24B Residente)",
        order: 4,
        description: "Valida che tutti i test del manifest siano verdi (GREEN_LIGHT) e che i contratti DTO/UI siano rispettati.",
        keyResponsibilities: [
          "Audit Checklist: Symbol Audit (`VERIFIED_EXISTING_SYMBOLS` intatti, `PLANNED_NEW_SYMBOLS` completi), zero TODO e suite test 100% verde.",
          "Emissione del verdetto finale `### VERDICT: GREEN_LIGHT` o `### VERDICT: KO_RETRY` con `KO_PACKET` chirurgico.",
        ],
        mandatoryRules: [
          "Stop condition immediata: appena `RunTargetedTestsCondensed` e `LspGetDiagnostics` sono verdi, chiudere il task con `GREEN_LIGHT`.",
        ],
      },
      {
        name: "Autodidatta",
        title: "Autodidatta / Context Master (Slot C — :8090 Post-Task)",
        order: 5,
        description: "Meta-apprendimento post-task sulle sonde diagnostiche aggiornando `master_skill.md` e `llm_guide.md` entro 120 righe.",
        keyResponsibilities: [
          "Analizzare `logs/tool_failures.jsonl` e `logs/excessive_turns.jsonl` al completamento del task.",
          "Aggiornare in-place `master_skill.md` e `llm_guide.md` mantenendo il budget massimo di 120 righe e azzerare le sonde.",
        ],
        mandatoryRules: [
          "Budget rigoroso max 120 righe; nessun append di log grezzi.",
        ],
      },
    ],
  },

  docs_gen: {
    category: "docs_gen",
    name: "Docs Gen",
    label: "Docs Gen (Generazione Documentazione)",
    description: "Creazione, revisione e aggiornamento di documentazione tecnica, README, API reference, guide e diagrammi.",
    roles: [
      {
        name: "TechnicalWriter",
        title: "Technical Writer / Redattore Tecnico",
        order: 1,
        description: "Struttura e redige la documentazione con chiarezza, accuratezza e diagrammi Mermaid.",
        keyResponsibilities: [
          "Progettazione struttura informativa in Markdown standard con diagrammi Mermaid.",
        ],
        mandatoryRules: [
          "Fedeltà assoluta allo stato reale del codice e alle configurazioni del repository.",
        ],
      },
      {
        name: "CodeInspector",
        title: "Code Inspector / Validatore di Fedeltà Tecnica",
        order: 2,
        description: "Verifica che percorsi, firme e porte documentate corrispondano al codice reale.",
        keyResponsibilities: [
          "Ispezione codice sorgente (`read`, `grep`, `glob`) per validare endpoint e configurazioni.",
        ],
        mandatoryRules: [
          "Vietato approvare documentazione con endpoint o parametri inesistenti.",
        ],
      },
      {
        name: "Autodidatta",
        title: "Autodidatta / Meta-Apprendimento Documentale",
        order: 3,
        description: "Consolida linee guida e resetta le sonde diagnostiche.",
        keyResponsibilities: ["Reset file di log diagnostici post-task."],
        mandatoryRules: ["Esecuzione post-validazione."],
      },
    ],
  },

  analysis_audit: {
    category: "analysis_audit",
    name: "Analysis Audit",
    label: "Analysis Audit (Audit e Analisi Codice)",
    description: "Audit di sicurezza, vulnerabilità, profiling prestazioni e analisi statica.",
    roles: [
      {
        name: "SecurityAuditor",
        title: "Security Auditor / Analista Vulnerabilità",
        order: 1,
        description: "Scansione falle OWASP, SQL/JPQL injection, XSS, RBAC e secret.",
        keyResponsibilities: ["Classificazione severità ([CRITICO], [ALTO], [MEDIO], [INFO]) con prova documentata."],
        mandatoryRules: ["Audit read-only senza alterare file di produzione."],
      },
      {
        name: "PerformanceAnalyst",
        title: "Performance Analyst / Profiler di Sistema",
        order: 2,
        description: "Analisi query N+1 JPA/Hibernate, colli di bottiglia I/O e memoria.",
        keyResponsibilities: ["Proposte di ottimizzazione con indici, paginazione e caching."],
        mandatoryRules: ["Fornire prove analitiche del guadagno atteso."],
      },
      {
        name: "StaticAnalyzer",
        title: "Static Analyzer / Compliance & Code Quality",
        order: 3,
        description: "Verifica conformità linters, modularità e debito tecnico.",
        keyResponsibilities: ["Esecuzione linters e segnalazione dead code."],
        mandatoryRules: ["Indicazioni puntuali per il refactoring."],
      },
      {
        name: "Autodidatta",
        title: "Autodidatta / Meta-Apprendimento Audit",
        order: 4,
        description: "Consolidamento best practice e reset sonde.",
        keyResponsibilities: ["Aggiornamento schede e reset log."],
        mandatoryRules: ["Budget max 120 righe."],
      },
    ],
  },

  quick_query: {
    category: "quick_query",
    name: "Quick Query",
    label: "Quick Query (Risposte Dirette)",
    description: "Risposte dirette e immediate a quesiti o chiarimenti senza modifiche al codice.",
    roles: [
      {
        name: "AssistantExplainer",
        title: "Assistant / Explainer",
        order: 1,
        description: "Fornisce risposte puntuali basate sul repository.",
        keyResponsibilities: ["Rispondere direttamente consultando in sola lettura solo ciò che serve."],
        mandatoryRules: ["NON eseguire modifiche (`edit`, `write`) sul repository."],
      },
      {
        name: "Autodidatta",
        title: "Autodidatta / Post-Query Verification",
        order: 2,
        description: "Verifica assenza anomalie nelle sonde.",
        keyResponsibilities: ["Reset sonde se necessario."],
        mandatoryRules: ["Esecuzione leggera."],
      },
    ],
  },
};

const KEYWORDS_DOCS: string[] = [
  "documenta", "documentazione", "readme", "api doc", "javadoc", "typedoc", "jsdoc",
  "manuale", "guida", "specifica tecnica", "changelog", "docs", "documentation",
  "documentare", "documenti", "scrivi la guida", "scrivi documentazione", "crea documentazione",
  "markdown doc", "architecture doc", "guida operativa", "release notes",
];

const KEYWORDS_AUDIT: string[] = [
  "audit", "sicurezza", "security", "vulnerabilità", "vulnerabilita", "vulnerability",
  "cve", "pen test", "penetration test", "performance", "prestazioni", "profiling",
  "benchmark", "collo di bottiglia", "bottleneck", "static analysis", "analisi statica",
  "code quality", "qualità del codice", "sonarqube", "linter", "memory leak", "leak",
  "ispezione codice", "ispeziona sicurezza", "code review", "analisi vulnerabilita", "sql injection",
];

const KEYWORDS_CODE_DEV: string[] = [
  "crea", "sviluppa", "modifica", "implementa", "aggiungi", "elimina", "rimuovi",
  "fix", "correggi", "risolvi", "bug", "refactor", "patch", "endpoint", "controller",
  "service", "componente", "classe", "funzione", "script", "unit test", "e2e test",
  "build", "compila", "programma", "fai funzionare", "metti a posto", "migliora il codice",
  "nuova feature", "integrazione", "backend", "frontend", "scrivi codice", "write code",
  "create", "develop", "implement", "change", "update", "replace", "repair",
];

const KEYWORDS_QUICK_QUERY_STARTS: string[] = [
  "cosa fa", "come funziona", "spiegami", "perché", "perche", "cosa significa",
  "chiariscimi", "qual è", "quale", "dove si trova", "elenca", "elencami", "mostrami",
  "what is", "how does", "explain", "tell me", "difference between", "where is",
  "help", "aiuto", "ciao", "hello", "hi", "chi sei", "dimmi come", "puoi dirmi",
];

export function classifyRequest(prompt: string): RouteClassification {
  const cleanPrompt = (prompt || "").trim();
  const lower = cleanPrompt.toLowerCase();

  if (!cleanPrompt || lower === "ciao" || lower === "hello" || lower === "help" || lower === "hi") {
    const def = ROUTE_DEFINITIONS.quick_query;
    return {
      category: "quick_query",
      name: def.name,
      label: def.label,
      description: def.description,
      roles: def.roles,
      reasoning: "Prompt vuoto, saluto o richiesta di help generale: attivato percorso Quick Query.",
      confidence: 0.95,
      triggerKeywords: cleanPrompt ? [lower] : ["<empty>"],
      recommendedGuidance: buildRoutingGuidanceFromDef(def, "Prompt sintetico o di benvenuto."),
    };
  }

  if (lower.startsWith("/doc") || lower.startsWith("/docs")) {
    return buildClassificationResult(ROUTE_DEFINITIONS.docs_gen, "Comando esplicito di documentazione.", 1.0, ["/docs"]);
  }
  if (lower.startsWith("/audit") || lower.startsWith("/security") || lower.startsWith("/sec")) {
    return buildClassificationResult(ROUTE_DEFINITIONS.analysis_audit, "Comando esplicito di audit/security.", 1.0, ["/audit"]);
  }
  if (lower.startsWith("/code") || lower.startsWith("/dev") || lower.startsWith("/plan") || lower.startsWith("/implement")) {
    return buildClassificationResult(ROUTE_DEFINITIONS.code_dev, "Comando esplicito di sviluppo/codice.", 1.0, ["/code"]);
  }
  if (lower.startsWith("/ask") || lower.startsWith("/query") || lower.startsWith("/explain")) {
    return buildClassificationResult(ROUTE_DEFINITIONS.quick_query, "Comando esplicito di query informativa.", 1.0, ["/ask"]);
  }

  const matchesDocs = KEYWORDS_DOCS.filter((k) => lower.includes(k));
  const matchesAudit = KEYWORDS_AUDIT.filter((k) => lower.includes(k));
  const matchesCodeDev = KEYWORDS_CODE_DEV.filter((k) => lower.includes(k));
  const isQuestionStart = KEYWORDS_QUICK_QUERY_STARTS.some((q) => lower.startsWith(q) || lower.includes(" " + q));

  const isTargetingDocs =
    matchesDocs.length > 0 &&
    ["readme", "document", "guida", "manuale", "javadoc", "typedoc", "jsdoc", "changelog", "specifica", "docs"].some((w) =>
      lower.includes(w)
    );

  const hasCodeFixOrRefactor = ["bug", "fix", "correggi", "risolvi", "refactor", "patch", "metti a posto", "fai funzionare"].some((k) =>
    lower.includes(k)
  );
  const hasCodeDevVerb = ["sviluppa", "implementa", "programma"].some((k) => lower.includes(k));

  if (isTargetingDocs && !hasCodeFixOrRefactor && !hasCodeDevVerb) {
    return buildClassificationResult(
      ROUTE_DEFINITIONS.docs_gen,
      `Richiesta orientata alla documentazione ('${matchesDocs.join(", ")}').`,
      0.9,
      matchesDocs
    );
  }

  if (matchesAudit.length > 0 && !hasCodeFixOrRefactor && !hasCodeDevVerb) {
    return buildClassificationResult(
      ROUTE_DEFINITIONS.analysis_audit,
      `Richiesta di audit sicurezza, performance o analisi statica ('${matchesAudit.join(", ")}').`,
      0.9,
      matchesAudit
    );
  }

  if (isQuestionStart && !hasCodeFixOrRefactor && !hasCodeDevVerb) {
    return buildClassificationResult(
      ROUTE_DEFINITIONS.quick_query,
      "Domanda informativa/esplicativa senza modifiche al codice.",
      0.88,
      ["question_pattern"]
    );
  }

  if (hasCodeFixOrRefactor || hasCodeDevVerb || matchesCodeDev.length > 0) {
    return buildClassificationResult(
      ROUTE_DEFINITIONS.code_dev,
      `Richiesta operativa di sviluppo o modifica codice ('${matchesCodeDev.join(", ")}').`,
      0.85,
      matchesCodeDev
    );
  }

  if (lower.endsWith("?") && !hasCodeFixOrRefactor && !hasCodeDevVerb) {
    return buildClassificationResult(
      ROUTE_DEFINITIONS.quick_query,
      "Richiesta formulata come quesito.",
      0.75,
      ["question_mark"]
    );
  }

  return buildClassificationResult(
    ROUTE_DEFINITIONS.code_dev,
    "Richiesta operativa generica: attivato percorso predefinito Code Dev.",
    0.7,
    ["default_code_dev"]
  );
}

function buildClassificationResult(
  def: RouteDefinition,
  reasoning: string,
  confidence: number,
  triggerKeywords: string[]
): RouteClassification {
  return {
    category: def.category,
    name: def.name,
    label: def.label,
    description: def.description,
    roles: def.roles,
    reasoning,
    confidence,
    triggerKeywords,
    recommendedGuidance: buildRoutingGuidanceFromDef(def, reasoning),
  };
}

export function buildRoutingGuidance(classification: RouteClassification): string {
  const def = ROUTE_DEFINITIONS[classification.category];
  return buildRoutingGuidanceFromDef(def, classification.reasoning);
}

function buildRoutingGuidanceFromDef(def: RouteDefinition, reasoning: string): string {
  const roleList = def.roles
    .map((r) => {
      const resp = r.keyResponsibilities.map((x) => `   * ${x}`).join("\n");
      const rules = r.mandatoryRules.map((x) => `   ! [VINCOLO]: ${x}`).join("\n");
      return ` ${r.order}. **${r.name}** (${r.title}):\n${resp}\n${rules}`;
    })
    .join("\n\n");

  let fsmEmphasis = "";
  if (def.category === "code_dev") {
    fsmEmphasis = [
      "",
      "> 🏛️ **PROTOCOLLO SINGLE-SWAP TDD & BLACKBOARD**:",
      "> 1. **PLANNER (Slot A — Qwen 27B)**: Esplora con `CodeGraphBlastRadius` + `SearchKbRag` (Mermaid/Tabelle), scrive i test E2E/integrazione nelle sole cartelle test (`src/main/**` e `src/app/**` sono READ-ONLY) e chiude chiamando `CommitPlannerSpecAndRedGate`.",
      "> 2. **RED-GATE & SINGOLO SWAP VRAM**: `CommitPlannerSpecAndRedGate` verifica che il test fallisca per motivi funzionali (`VALID_TDD_RED`), blocca tutti i test in sola lettura ed esegue **un unico hot-swap** verso Liquid 24B con reset completo della chat.",
      "> 3. **DEVELOPER + TESTER + CRITIC (Slot B — Liquid 24B Residente)**: Implementa `PLANNED_NEW_SYMBOLS` con `LspReplaceSymbol`/`edit`, verifica con `LspGetDiagnostics` e `RunTargetedTestsCondensed` (log distillati su `:8090`) senza mai scaricare Liquid dalla VRAM.",
      "> 4. **AUTODIDATTA (Slot C — :8090)**: Al verdetto `GREEN_LIGHT`, distilla eventuali errori sonde in `master_skill.md` e `llm_guide.md` (max 120 righe).",
      "",
    ].join("\n");
  }

  return [
    `\n## 🧭 ROUTER DISPATCHER: Percorso Attivato -> ${def.label}`,
    `> **Motivazione Routing**: ${reasoning}`,
    `> **Descrizione Percorso**: ${def.description}`,
    "",
    "### 📋 Sequenza Ruoli e Vincoli Operativi Attivi:",
    roleList,
    fsmEmphasis,
    "### 🛑 Criteri di Stop e Chiusura Task:",
    def.category === "code_dev"
      ? "- Il ciclo si completa quando `RunTargetedTestsCondensed` e `LspGetDiagnostics` sono verdi e il Critic emette `### VERDICT: GREEN_LIGHT`.\n- A valle dell'approvazione finale, l'agente cede il controllo ad **Autodidatta** per l'aggiornamento delle schede e la pulizia delle sonde."
      : "- Completare il compito rispettando la sequenza dei ruoli attivati.\n- A conclusione, il ruolo **Autodidatta** provvede al consolidamento delle linee guida e al reset delle sonde.",
    "================================================================================\n",
  ].join("\n");
}
