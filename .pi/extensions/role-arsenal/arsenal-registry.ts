import type { LCPhase } from "../_shared/session-phase.ts";

export interface ArsenalToolSpec {
  order: number;
  name: string;
  role: LCPhase | "SHARED";
  stepTitle: string;
  guidance: string;
}

export const SHARED_TOOLS: ArsenalToolSpec[] = [
  {
    order: 0,
    name: "read",
    role: "SHARED",
    stepTitle: "Lettura Mirata File",
    guidance: "Leggi porzioni mirate di file (con offset/limit) usando SEMPRE percorsi relativi (es. src/...). Non indovinare path a memoria.",
  },
  {
    order: 0,
    name: "grep",
    role: "SHARED",
    stepTitle: "Ricerca Testuale Scoped",
    guidance: "Cerca pattern esatti quando il simbolo non è ancora noto. Usa percorsi relativi.",
  },
  {
    order: 0,
    name: "glob",
    role: "SHARED",
    stepTitle: "Ricerca Percorsi",
    guidance: "Individua file per pattern di percorso PRIMA di leggere o modificare. Non indovinare nomi di file o cartelle.",
  },
];

export const ROLE_ARSENALS: Record<LCPhase, ArsenalToolSpec[]> = {
  PLANNER: [
    {
      order: 1,
      name: "CodeGraphBlastRadius",
      role: "PLANNER",
      stepTitle: "Step 1 — Mappa Dipendenze & Blast Radius (Java + Angular)",
      guidance: "USA PRIMA QUESTO per individuare controller REST, DTO, Service Java e Componenti/Service Angular collegati.",
    },
    {
      order: 2,
      name: "SearchKbRag",
      role: "PLANNER",
      stepTitle: "Step 2 — Knowledge Base & Linee Guida (Mermaid / Tabelle)",
      guidance: "POI USA QUESTO per interrogare specifiche funzionali, PDF/Word (MarkItDown) e linee guida sintetizzate via :8090.",
    },
    {
      order: 3,
      name: "read",
      role: "PLANNER",
      stepTitle: "Step 3 — Verifica Firme Reali ([VERIFIED])",
      guidance: "Leggi esclusivamente i file target emersi dagli step 1-2 usando percorsi relativi (es. src/...). Non usare MAI percorsi assoluti e non inserire spazi nei package Java o nelle cartelle.",
    },
    {
      order: 4,
      name: "write",
      role: "PLANNER",
      stepTitle: "Step 4 — Creazione Test E2E / Integrazione (TDD)",
      guidance: "Crea o aggiorna i test E2E Playwright o di integrazione nelle sole cartelle di test (src/test/**, *.spec.ts, e2e/**).",
    },
    {
      order: 5,
      name: "CommitPlannerSpecAndRedGate",
      role: "PLANNER",
      stepTitle: "Step 5 — Validazione Red-Gate & Handoff Single-Swap",
      guidance: "Salva SPEC_PACKET + Manifest test, verifica che il test fallisca per motivi funzionali (VALID_TDD_RED) e avvia lo swap verso Liquid.",
    },
  ],

  CODER: [
    {
      order: 1,
      name: "LspFindSymbolAndRefs",
      role: "CODER",
      stepTitle: "Step 1 — Navigazione Semantica LSP / AST",
      guidance: "USA PRIMA QUESTO per trovare definizione esatta e riferimenti di classi Java o servizi/componenti Angular.",
    },
    {
      order: 2,
      name: "DbInspectSchema",
      role: "CODER",
      stepTitle: "Step 2 — Verifica Schema DB (Read-Only)",
      guidance: "Se tocchi Entity JPA, DTO o query SQL, verifica prima colonne e vincoli reali delle tabelle.",
    },
    {
      order: 3,
      name: "LspReplaceSymbol",
      role: "CODER",
      stepTitle: "Step 3 — Chirurgia Simbolica / Edit Mirato",
      guidance: "Applica modifiche a livello di simbolo/metodo (o usa `edit` chirurgico) sui soli file applicativi (i test sono bloccati in sola lettura).",
    },
    {
      order: 4,
      name: "LspGetDiagnostics",
      role: "CODER",
      stepTitle: "Step 4 — Diagnostica Istantanea Tipi & Compilazione",
      guidance: "Verifica subito errori TypeScript/Java sul file modificato prima di lanciare la suite completa.",
    },
    {
      order: 5,
      name: "RunTargetedTestsCondensed",
      role: "CODER",
      stepTitle: "Step 5 — Esecuzione Test & Verifica E2E (Condensati via :8090)",
      guidance: "Esegui i test del manifest: gli errori vengono distillati in max 20 righe senza scaricare Liquid dalla VRAM.",
    },
    {
      order: 6,
      name: "BrowserNavigate",
      role: "CODER",
      stepTitle: "Step 6 — Ispezione Browser & Errori Console/Network",
      guidance: "Per task frontend Angular, verifica il rendering reale e controlla con `BrowserErrors` che console e XHR siano puliti.",
    },
  ],

  DEVELOPER: [
    {
      order: 1,
      name: "edit",
      role: "DEVELOPER",
      stepTitle: "Step 1 — Modifica Chirurgica Verbatim",
      guidance: "Applica le correzioni chirurgiche di 2-4 righe sui file target noti.",
    },
    {
      order: 2,
      name: "read",
      role: "DEVELOPER",
      stepTitle: "Step 2 — Lettura Righe Esatte",
      guidance: "Leggi le righe esatte in caso di disallineamento prima di riprovare l'edit.",
    },
    {
      order: 3,
      name: "bash",
      role: "DEVELOPER",
      stepTitle: "Step 3 — Esecuzione Test & Build",
      guidance: "Esegui i comandi nativi del progetto (es. mvn test, npm test, pytest) per validare i fix.",
    },
  ],

  TESTER: [
    {
      order: 1,
      name: "RunTargetedTestsCondensed",
      role: "TESTER",
      stepTitle: "Step 1 — Esecuzione Suite Test & Log Condenser (:8090)",
      guidance: "Lancia i test unitari, di integrazione ed E2E bloccati dal Planner con sintesi automatica degli errori.",
    },
    {
      order: 2,
      name: "BrowserNavigate",
      role: "TESTER",
      stepTitle: "Step 2 — Collaudo E2E Headless",
      guidance: "Naviga le rotte Angular e verifica i selettori `data-testid` dichiarati nel contratto.",
    },
    {
      order: 3,
      name: "BrowserErrors",
      role: "TESTER",
      stepTitle: "Step 3 — Audit Console & Network Errors",
      guidance: "Verifica l'assenza di eccezioni JS o chiamate HTTP >= 400.",
    },
  ],

  CRITIC: [
    {
      order: 1,
      name: "RunTargetedTestsCondensed",
      role: "CRITIC",
      stepTitle: "Step 1 — Verifica Finale Suite Completa",
      guidance: "Conferma che tutti i test del manifest siano verdi (exitCode 0).",
    },
    {
      order: 2,
      name: "LspGetDiagnostics",
      role: "CRITIC",
      stepTitle: "Step 2 — Audit Compilazione & Tipi",
      guidance: "Verifica zero warning/errori di compilazione sui file toccati.",
    },
  ],

  AUTODIDATTA: [
    {
      order: 1,
      name: "read",
      role: "AUTODIDATTA",
      stepTitle: "Step 1 — Lettura Sonde & Guide",
      guidance: "Ispeziona `master_skill.md` e `llm_guide.md` mantenendo il tetto massimo di 120 righe.",
    },
  ],
};

const BASE_PLUMBING_TOOLS = new Set([
  "read",
  "grep",
  "glob",
  "find",
  "ls",
  "bash",
  "EvidenceList",
  "EvidenceGet",
]);

export function getAllowedToolsForPhase(phase: LCPhase): Set<string> {
  const allowed = new Set<string>(BASE_PLUMBING_TOOLS);

  if (phase === "PLANNER") {
    allowed.add("CodeGraphBlastRadius");
    allowed.add("SearchKbRag");
    allowed.add("CommitPlannerSpecAndRedGate");
    allowed.add("write");
    allowed.add("edit");
    allowed.add("dispatch");
    allowed.add("webfetch");
    allowed.add("websearch");
    allowed.add("BrowserNavigate");
    allowed.add("BrowserSnapshot");
    allowed.add("BrowserClick");
    allowed.add("BrowserType");
    allowed.add("BrowserSelect");
    allowed.add("BrowserScroll");
    allowed.add("BrowserExtract");
    allowed.add("BrowserEvaluate");
    allowed.add("BrowserWait");
    allowed.add("BrowserBack");
    allowed.add("BrowserHistory");
    allowed.add("BrowserScreenshot");
    allowed.add("BrowserErrors");
    return allowed;
  }

  // CODER, TESTER, CRITIC all run on resident Liquid 24B (zero swap, full IDE + E2E verify kit)
  if (phase === "CODER" || phase === "TESTER" || phase === "CRITIC") {
    allowed.add("CommitPlannerSpecAndRedGate");
    allowed.add("LspFindSymbolAndRefs");
    allowed.add("DbInspectSchema");
    allowed.add("LspReplaceSymbol");
    allowed.add("LspGetDiagnostics");
    allowed.add("RunTargetedTestsCondensed");
    allowed.add("edit");
    allowed.add("write");
    allowed.add("BrowserNavigate");
    allowed.add("BrowserSnapshot");
    allowed.add("BrowserClick");
    allowed.add("BrowserType");
    allowed.add("BrowserSelect");
    allowed.add("BrowserScroll");
    allowed.add("BrowserExtract");
    allowed.add("BrowserEvaluate");
    allowed.add("BrowserWait");
    allowed.add("BrowserBack");
    allowed.add("BrowserHistory");
    allowed.add("BrowserScreenshot");
    allowed.add("BrowserErrors");
    return allowed;
  }

  return allowed;
}

export function renderOrderedArsenalGuidance(phase: LCPhase): string {
  const specs = ROLE_ARSENALS[phase] || ROLE_ARSENALS.PLANNER;
  const rows = specs.map(
    (s) => `${s.order}. **\`${s.name}\`** (${s.stepTitle}): ${s.guidance}`
  );
  const phaseLockBanner =
    phase === "PLANNER"
      ? [
          "### 🔒 PALETTO FASE PLANNER (ENFORCED AT RUNTIME):",
          "- **Sorgenti applicativi in SOLA LETTURA**: è VIETATO chiamare `edit` o `write` su file applicativi in fase `PLANNER`. Non basta scrivere nel testo 'passo a Coder': il blocco è applicato dai hook di runtime.",
          "- **NON ripetere chiamate bloccate**: se ricevi `[BLOCCO PLANNER TDD]`, fermati subito dall'usare `edit`.",
          "- **Come passare a `CODER`**: scrivi i test nelle cartelle test + chiama `CommitPlannerSpecAndRedGate`, OPPURE crea `SPEC_PACKET.md` con `write` (o emetti `# SPEC_PACKET` nella risposta senza chiamare `edit`).",
          "",
        ]
      : [
          `### 🔓 FASE ${phase} ATTIVA:`,
          "- I file applicativi sono modificabili in modo chirurgico (`edit` / `LspReplaceSymbol`); eventuali test sigillati dal Red-Gate restano in sola lettura.",
          "- Se un `edit` fallisce o viene bloccato, NON ripeterlo identico: usa `read` per verificare il testo esatto.",
          "",
        ];

  return [
    `### 🏛️ RASTRELLIERA TOOL ORDINATA — FASE ATTIVA: ${phase}`,
    ...phaseLockBanner,
    `Usa gli strumenti **in fila nell'ordine indicato** (i tool appartenenti ad altri ruoli sono disabilitati):`,
    ...rows,
    "",
    "### ⚠️ REGOLE MANDATARIE PERCORSI E RAGIONAMENTO:",
    "- **Percorsi Relativi Obbligatori**: opera SEMPRE con percorsi relativi al workspace root (es. `src/...`). È SEVERAMENTE VIETATO usare percorsi assoluti (`/home/...`, `/root/...`).",
    "- **Nessuna Ipotesi sui Nomi**: usa SEMPRE `glob` o `find` per individuare i percorsi reali prima di chiamare `read`, `edit`, `write` o `ls`.",
    "- **Zero Spazi nei Percorsi**: non inserire MAI spazi inventati nei nomi di package o directory.",
    "- **Formato Ragionamento**: ragiona nei tag `<think>...</think>`. Chiudi SEMPRE `</think>` prima di invocare i tool. MAI emettere tool call dentro `<think>`.",
  ].join("\n");
}
