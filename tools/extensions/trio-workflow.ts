import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { existsSync, readFileSync } from "node:fs";
import { basename } from "node:path";

/**
 * Trio Workflow Extension for little-coder: Planner - Coder - Critic
 *
 * 1) Roles & Responsibilities:
 *    - Planner: Reads requirements, decomposes into subtasks (files, functions, tests), defines acceptance criteria.
 *    - Coder: Implements strictly following the plan. Edits only what Critic specifies after each review.
 *    - Critic: Writes and runs tests (via bash), reviews logic, edge cases, security, conformance, outputs VERDICT.
 * 2) Loop & Stop Criteria:
 *    - Typical cycle: Planner -> Coder -> Critic.
 *    - Max 2-3 feedback rounds if corrections needed.
 *    - Stops when Critic approves or when max rounds threshold is reached.
 * 3) Project Guidelines & Stack Context:
 *    - Automatically injects user-provided project guidelines (.md) into the context for all roles.
 */

type Role = "planner" | "coder" | "critic" | "idle";

interface TrioState {
  round: number;
  maxRounds: number;
  activeRole: Role;
  lastVerdict: string | null;
  pendingDirective: string | null;
}

let activeGuidelinesPath: string | null = process.env.LITTLE_CODER_GUIDELINES_FILE || null;
let guidelinesInjected = false;

function resolveGuidelinesContent(): { path: string; content: string } | null {
  const candidate = activeGuidelinesPath || (existsSync("PROJECT_GUIDELINES.md") ? "PROJECT_GUIDELINES.md" : existsSync("GUIDELINES.md") ? "GUIDELINES.md" : null);
  if (candidate && existsSync(candidate)) {
    try {
      const content = readFileSync(candidate, "utf-8").trim();
      if (content.length > 0) return { path: candidate, content };
    } catch {
      // unreadable
    }
  }
  return null;
}

const state: TrioState = {
  round: 1,
  maxRounds: 3,
  activeRole: "idle",
  lastVerdict: null,
  pendingDirective: null,
};

const honey = (s: string) => `\x1b[38;2;225;90;31m${s}\x1b[39m`;
const cyan = (s: string) => `\x1b[36m${s}\x1b[39m`;
const green = (s: string) => `\x1b[32m${s}\x1b[39m`;
const red = (s: string) => `\x1b[31m${s}\x1b[39m`;
const gray = (s: string) => `\x1b[90m${s}\x1b[39m`;

function updateWidget(ctx: any): void {
  if (!ctx?.hasUI || !ctx?.ui?.setWidget) return;
  if (state.activeRole === "idle" && !state.lastVerdict) {
    ctx.ui.setWidget("trio-status", undefined, { placement: "belowEditor" });
    return;
  }
  const roleColor = state.activeRole === "planner" ? cyan("PLANNER") :
                    state.activeRole === "coder" ? honey("CODER") :
                    state.activeRole === "critic" ? (state.lastVerdict === "APPROVATO" ? green("CRITIC ✓") : red("CRITIC ✗")) :
                    gray("IDLE");
  const verdictText = state.lastVerdict ? ` | Esito: ${state.lastVerdict === "APPROVATO" ? green("APPROVATO") : red("DA CORREGGERE")}` : "";
  const line = `${honey("⚡ [Trio Loop]")} Round ${state.round}/${state.maxRounds} | Ruolo: ${roleColor}${verdictText}`;
  try {
    ctx.ui.setWidget("trio-status", [line], { placement: "belowEditor" });
  } catch {
    // widget surface unavailable in some modes
  }
}

export default function (pi: ExtensionAPI) {
  // Command: /workflow or /trio
  pi.registerCommand("workflow", {
    description: "Mostra lo stato e la guida della metodologia Trio (Planner -> Coder -> Critic)",
    handler: async (_args: string, ctx: any) => {
      const summary = [
        "Metodologia di Sviluppo: Planner -> Coder -> Critic",
        "--------------------------------------------------",
        `Stato attuale: Round ${state.round}/${state.maxRounds} | Ruolo: ${state.activeRole.toUpperCase()}`,
        state.lastVerdict ? `Ultimo verdetto: ${state.lastVerdict}` : "Nessun verdetto recente.",
        "",
        "Ruoli disponibili:",
        "  /planner [task] - Attiva il ruolo Planner (scomposizione file/funzioni/test e criteri di accettazione)",
        "  /coder          - Attiva il ruolo Coder (implementazione rigorosa del piano, fix mirati)",
        "  /critic         - Attiva il ruolo Critic (esecuzione test via bash, review mirata, verdetto)",
        "  /reset-trio     - Resetta il contatore del loop al Round 1",
        "",
        "Criteri di stop:",
        "  - Il loop termina quando il Critic emette 'VERDICT: APPROVATO'",
        "  - Se il Critic emette 'VERDICT: DA CORREGGERE', il Coder corregge (max 3 round).",
      ].join("\n");
      ctx.ui?.notify?.(summary, "info");
      updateWidget(ctx);
    },
  });

  // Alias /trio
  pi.registerCommand("trio", {
    description: "Alias di /workflow",
    handler: async (_args: string, ctx: any) => {
      const summary = `Trio Loop: Round ${state.round}/${state.maxRounds} | Ruolo: ${state.activeRole.toUpperCase()}\nUsa /planner, /coder, /critic per guidare i ruoli.`;
      ctx.ui?.notify?.(summary, "info");
      updateWidget(ctx);
    },
  });

  // Command: /planner
  pi.registerCommand("planner", {
    description: "Attiva il ruolo Planner: scompone il task, elenca file/funzioni/test e definisce criteri di accettazione",
    handler: async (args: string, ctx: any) => {
      state.activeRole = "planner";
      state.lastVerdict = null;
      state.pendingDirective = [
        "## RUOLO ATTIVO: PLANNER",
        "Sei il PLANNER. Analizza requirement, stack tecnologico e linee guida di progetto.",
        "Compiti obbligatori:",
        "1. ANALISI PREVENTIVA DEL BLAST RADIUS (Code Intelligence Tier 2):",
        "   Prima di toccare il codice o creare sotto-task, consulta SEMPRE l'impatto transitivo con il tool 'CodeGraphBlastRadius' o via CLI con 'python3 tools/server/serena_lsp_bridge.py route --intent blast_radius --target <modulo_o_simbolo>'.",
        "   Verifica quali file, chiamanti, rotte REST o chiamate frontend saranno impattati.",
        "2. SCOMPOSIZIONE IN SOTTO-TASK / MILESTONES (Obbligatorio per task articolati ed enterprise):",
        "   Scomponi il lavoro in una sequenza ordinata di Sotto-Task atomici e verificabili singolarmente.",
        "   Per ciascun Sotto-Task definisci espressamente:",
        "   - Sotto-Task N: [Nome e Scopo conciso]",
        "   - File / Classi da toccare o creare",
        "   - Comando di Test specifico per il Critic (es. './mvnw test -Dtest=OrderServiceTest', 'ng test --watch=false --browsers=ChromeHeadlessNoSandbox --include=...', 'npx vitest run ...')",
        "   - Criteri di accettazione precisi (cosa rende il sotto-task 'done')",
        "3. Definisci i Criteri di Accettazione Complessivi del progetto.",
        "NON scrivere codice operativo nei file di produzione né fare modifiche adesso: produci solo il piano chiaro.",
      ].join("\n");
      updateWidget(ctx);
      ctx.ui?.notify?.(`[Trio] Ruolo impostato su: PLANNER. Round ${state.round}/${state.maxRounds}`, "info");
      if (args && args.trim().length > 0) {
        pi.sendUserMessage(args.trim());
      }
    },
  });

  // Command: /coder
  pi.registerCommand("coder", {
    description: "Attiva il ruolo Coder: implementa rigorosamente il piano del Planner o applica i fix del Critic",
    handler: async (args: string, ctx: any) => {
      state.activeRole = "coder";
      state.pendingDirective = [
        "## RUOLO ATTIVO: CODER (Developer)",
        "Sei il CODER. Il tuo compito è implementare fedelmente il piano stabilito dal Planner.",
        "Regole operative:",
        "1. MODIFICHE CHIRURGICHE AST-SAFE (Code Intelligence Tier 1):",
        "   Per modifiche a prova di sintassi, utilizza la sostituzione chirurgica AST-safe con il tool 'LspReplaceSymbol' o via CLI 'python3 tools/server/serena_lsp_bridge.py replace-symbol', che valida l'AST ed esegue rollback automatico in caso di graffe spaiate o errori sintattici.",
        "2. LAVORO MILESTONE-BY-MILESTONE: Implementa SOLO il sotto-task corrente. NON toccare o anticipare sotto-task successivi finché il Critic non ha approvato il sotto-task corrente.",
        "3. Rispetta rigorosamente lo stack tecnologico (Java/Spring Boot, Angular, Artemis, Azure Pipelines) e le convenzioni di progetto.",
        "4. Se segui un feedback del Critic, correggi SOLO ciò che il Critic ha indicato come difetto.",
        "5. Ricorda: leggi sempre i file (con `read`) prima di editarli con `edit`.",
        "Implementa le modifiche con precisione chirurgica.",
      ].join("\n");
      updateWidget(ctx);
      ctx.ui?.notify?.(`[Trio] Ruolo impostato su: CODER. Round ${state.round}/${state.maxRounds}`, "info");
      if (args && args.trim().length > 0) {
        pi.sendUserMessage(args.trim());
      }
    },
  });

  // Command: /critic or /review
  const CRITIC_DIRECTIVE = [
    "## RUOLO ATTIVO: CRITIC (Tester + Reviewer)",
    "Sei il CRITIC / TESTER. Il tuo compito è verificare rigorosamente l'implementazione ed emettere il verdetto finale.",
    "",
    "### 🚫 PALETTI E DIVIETI ASSOLUTI DEL TESTER:",
    "1. NON eseguire MAI file non-eseguibili con bash o node: VIETATO 'bash file.html', 'node file.html', 'bash file.css', 'bash file.json'. Node.js non può eseguire file .html e fallisce con SyntaxError '<'.",
    "2. VIETATO MOCKARE DOM O CANVAS IN NODE.JS (Anti-Trap): Node.js è un ambiente di backend privo di DOM e rendering grafico. È SEVERAMENTE VIETATO tentare di eseguire codice che usa 'document', 'window', 'HTMLCanvasElement' o 'ctx' in Node.js o inventare mock complessi ('global.document = ...'). Se una funzione tocca il DOM o il Canvas, NON deve essere eseguita in Node.js.",
    "3. SANITY CHECK OBBLIGATORIO SUL TEST (Test Bug vs Code Bug): Se uno script di test o asserzione fallisce ('ReferenceError', 'AssertionError'):",
    "   - Verifica SEMPRE se è il test ad essere errato (coordinate sbagliate, formule invertite o incompatibilità d'ambiente Node senza DOM) prima di accusare il codice di produzione.",
    "   - Se il fallimento è 'document is not defined', il difetto è nel TEST, non nell'applicazione! NON toccare il codice di produzione.",
    "   - Massimo 1 tentativo di correzione dello script di test: se l'ambiente fallisce, passa subito all'Audit Statico.",
    "4. STOP ALL'OVER-VERIFICATION (Niente paranoie): Quando i requisiti del Planner sono soddisfatti, l'Audit Statico è superato e non vi sono errori di sintassi, emetti IMMEDIATAMENTE 'VERDICT: APPROVATO'. È vietato ciclare all'infinito o inventare requisiti extra.",
    "5. SE UNA CHIAMATA 'write' FALLISCE per token limit: il file NON esiste su disco! Riscrivilo o suddividilo.",
    "6. NON lanciare comandi interattivi o server in primo piano che bloccano il terminale (usa sempre 'ShellStart' per server in background).",
    "   - In Angular, VIETATO 'ng test' senza flag headless ('--watch=false --browsers=ChromeHeadlessNoSandbox')!",
    "",
    "### 🔄 GATING INCREMENTALE PER SOTTO-TASK (Milestone Loop):",
    "Se il Planner ha suddiviso il lavoro in Sotto-Task:",
    "1. Esegui SOLO il test specifico del Sotto-Task corrente (es. './mvnw test -Dtest=OrderServiceTest').",
    "2. Se il test passa, rilascia subito: VERDICT: APPROVATO (Subtask N: <nome>). Questo autorizza il Coder a iniziare il Subtask successivo.",
    "3. Se fallisce, elenca i difetti bloccanti: VERDICT: DA CORREGGERE (Subtask N).",
    "4. Solo quando tutti i sotto-task sono stati approvati, esegui la verifica integrata e rilascia il verdetto definitivo: VERDICT: APPROVATO.",
    "",
    "### 🛠️ GUIDA DI TESTING PER TIPO DI FILE E STACK TECNOLOGICO:",
    "• JAVA & SPRING BOOT MICROSERVICES (.java, pom.xml, build.gradle):",
    "  - Esegui sempre tramite wrapper: './mvnw test -Dtest=NomeTest' o './gradlew test --tests NomeTest'.",
    "  - Controller REST: usa '@WebMvcTest(Controller.class)' + MockMvc (status HTTP, jsonPath, validazione DTO).",
    "  - Service / Business Logic: unit test puri con '@ExtendWith(MockitoExtension.class)' e '@Mock'.",
    "  - Repository / Database: usa '@DataJpaTest' con H2 in-memory senza dipendere da database esterni.",
    "  - ActiveMQ Artemis in test: usa Embedded Broker ('spring.artemis.mode=embedded'). Testa producer e '@JmsListener' asincroni usando Awaitility ('await().untilAsserted(...)'). MAI pretendere un broker esterno attivo su porta 61616!",
    "  - Chiamate esterne: mockale con WireMock ('wiremock-spring-boot').",
    "• ANGULAR WEB APPLICATIONS (TypeScript, HTML, CSS):",
    "  - Test Runner Headless: usa 'npm run test -- --watch=false --browsers=ChromeHeadlessNoSandbox' oppure 'npx vitest run <file.spec.ts>'.",
    "  - Servizi HTTP: usa 'provideHttpClientTesting()' e 'HttpTestingController' per verificare URL e mockare risposte.",
    "  - Componenti UI: verifica binding ed eventi via 'TestBed'.",
    "  - Smoke Test Browser Playwright: avvia con ShellStart ('ng serve --port 4200'), naviga con 'BrowserNavigate http://localhost:4200' ed estrai con 'BrowserExtract' per verificare assenza di errori console.",
    "  - Linting: verifica qualità con 'npx ng lint'.",
    "• AZURE DEVOPS PIPELINES (azure-pipelines.yml):",
    "  - Audit statico YAML: indentazione a 2 spazi, struttura 'trigger', 'stages', 'jobs', 'steps'.",
    "  - Variabili: corretta sintassi compile-time '${{ parameters.xyz }}' vs runtime '$(var)'.",
    "  - Task ufficiali: validare compiti conformi ('Maven@4', 'NodeTool@0', 'PublishTestResults@2').",
    "• FILE HTML / JAVASCRIPT FRONTEND / CANVAS (.html, .js, .css):",
    "  - METODO PRIMARIO: AUDIT STATICO DOM & EVENTI (Massima affidabilità):",
    "    * Corrispondenza DOM: verifica riga per riga che tutti gli ID referenziati in JS (getElementById('score'), querySelector) esistano identici nell'HTML.",
    "    * Canvas & Dimensioni: verifica che il tag <canvas> esista e abbia larghezza/altezza definite, e che il loop di animazione sia avviato.",
    "    * Binding Controlli: verifica che gli event listener (tastiera, click bottoni) aggiornino correttamente lo stato.",
    "  - METODO SECONDARIO: LOGICA MATEMATICA PURA (Solo se isolata al 100% dal DOM): 'node -e "..."'.",
    "  - METODO TERZIARIO: BROWSER SMOKE TEST (con ShellStart webserver + BrowserNavigate + BrowserExtract).",
    "• FILE PYTHON (.py): sintassi ('python3 -m py_compile') e test ('pytest' o 'python3 test_*.py').",
    "• FILE C / C++ (.c, .cpp): compilazione con warning ('gcc -Wall -Wextra') e test binario.",
    "• SCRIPT BASH / SHELL (.sh): verifica sintassi ('bash -n script.sh') e test mirati.",
    "",
    "### 📋 FORMATO OBBLIGATORIO DEL REPORT CRITIC:",
    "Devi SEMPRE restituire il report strutturato esattamente così:",
    "### Report Review Critic",
    "- Tecnologia & Metodo di Test: (es. Spring Test MockMvc / Embedded Artemis / Angular Vitest / Audit Statico DOM)",
    "- Sotto-task sotto esame: (es. 'Subtask 2/4: Artemis Consumer' o 'Verifica Globale')",
    "- Output dei Test / Verifiche: (riassumi i controlli effettuati o output comandi)",
    "- Problemi riscontrati: (elenco puntato chiaro, oppure 'Nessuno')",
    "- Priorità: [BLOCCANTE] o [NON BLOCCANTE]",
    "- VERDICT: APPROVATO (Subtask N: <nome>) oppure VERDICT: DA CORREGGERE (Subtask N) oppure VERDICT: APPROVATO (finale)",
  ].join("\n");

  pi.registerCommand("critic", {
    description: "Attiva il ruolo Critic con paletti di testing per stack tecnologico",
    handler: async (args: string, ctx: any) => {
      state.activeRole = "critic";
      state.pendingDirective = CRITIC_DIRECTIVE;
      updateWidget(ctx);
      ctx.ui?.notify?.(`[Trio] Ruolo impostato su: CRITIC. Round ${state.round}/${state.maxRounds}`, "info");
      if (args && args.trim().length > 0) {
        pi.sendUserMessage(args.trim());
      } else {
        pi.sendUserMessage("Esegui i test e la review critica delle ultime modifiche seguendo la guida di testing del ruolo Critic.");
      }
    },
  });

  pi.registerCommand("review", {
    description: "Alias di /critic",
    handler: async (args: string, ctx: any) => {
      state.activeRole = "critic";
      state.pendingDirective = CRITIC_DIRECTIVE;
      updateWidget(ctx);
      ctx.ui?.notify?.(`[Trio] Avvio review Critic. Round ${state.round}/${state.maxRounds}`, "info");
      pi.sendUserMessage(args && args.trim().length > 0 ? args.trim() : "Esegui i test e la review del codice ora seguendo la guida di testing.");
    },
  });

  // Command: /reset-trio
  pi.registerCommand("reset-trio", {
    description: "Resetta il contatore del loop Trio a Round 1 e azzera il ruolo attivo",
    handler: async (_args: string, ctx: any) => {
      state.round = 1;
      state.activeRole = "idle";
      state.lastVerdict = null;
      state.pendingDirective = null;
      updateWidget(ctx);
      ctx.ui?.notify?.("Trio loop resettato al Round 1.", "info");
    },
  });

  // Command: /guidelines or /context
  pi.registerCommand("guidelines", {
    description: "Mostra o imposta il file di linee guida e stack tecnologico (.md) per il Trio",
    handler: async (args: string, ctx: any) => {
      const trimmed = args.trim();
      if (trimmed === "clear" || trimmed === "off" || trimmed === "reset") {
        activeGuidelinesPath = null;
        guidelinesInjected = false;
        ctx.ui?.notify?.("Linee guida di progetto disattivate.", "info");
        return;
      }
      if (trimmed.length > 0) {
        if (!existsSync(trimmed)) {
          ctx.ui?.notify?.(`File di linee guida non trovato: ${trimmed}`, "warning");
          return;
        }
        activeGuidelinesPath = trimmed;
        guidelinesInjected = false;
        ctx.ui?.notify?.(`Linee guida impostate: ${trimmed}. Verranno trasmesse al Trio nel prossimo turno.`, "info");
        return;
      }

      const g = resolveGuidelinesContent();
      if (g) {
        const preview = g.content.length > 350 ? g.content.slice(0, 350) + "...\n[visualizzazione troncata]" : g.content;
        ctx.ui?.notify?.(`📋 Linee guida attive (${basename(g.path)}):\n\n${preview}`, "info");
      } else {
        ctx.ui?.notify?.("Nessun file di linee guida attivo. Usa '/guidelines <file.md>' per caricarne uno.", "info");
      }
    },
  });

  pi.registerCommand("context", {
    description: "Alias di /guidelines",
    handler: async (args: string, ctx: any) => {
      const trimmed = args.trim();
      if (trimmed === "clear" || trimmed === "off" || trimmed === "reset") {
        activeGuidelinesPath = null;
        guidelinesInjected = false;
        ctx.ui?.notify?.("Linee guida di progetto disattivate.", "info");
        return;
      }
      if (trimmed.length > 0) {
        if (!existsSync(trimmed)) {
          ctx.ui?.notify?.(`File di linee guida non trovato: ${trimmed}`, "warning");
          return;
        }
        activeGuidelinesPath = trimmed;
        guidelinesInjected = false;
        ctx.ui?.notify?.(`Linee guida impostate: ${trimmed}. Verranno trasmesse al Trio nel prossimo turno.`, "info");
        return;
      }
      const g = resolveGuidelinesContent();
      if (g) {
        const preview = g.content.length > 350 ? g.content.slice(0, 350) + "...\n[visualizzazione troncata]" : g.content;
        ctx.ui?.notify?.(`📋 Linee guida attive (${basename(g.path)}):\n\n${preview}`, "info");
      } else {
        ctx.ui?.notify?.("Nessun file di linee guida attivo. Usa '/guidelines <file.md>' per caricarne uno.", "info");
      }
    },
  });

  // Tail-message injection on before_agent_start (preserves KV cache)
  pi.on("before_agent_start", async (_event, ctx) => {
    let combined = "";

    // 1. Inietta le linee guida di progetto se presenti e non ancora iniettate
    const g = resolveGuidelinesContent();
    if (g && !guidelinesInjected) {
      guidelinesInjected = true;
      combined += [
        "## 📋 LINEE GUIDA & STACK TECNOLOGICO DI PROGETTO (Caricate dall'utente)",
        `Sorgente: ${g.path}`,
        "",
        g.content,
        "",
        "**DIRETTIVA VINCOLANTE PER TUTTI I RUOLI (PLANNER, CODER, CRITIC)**:",
        "- Rispettate rigorosamente lo stack tecnologico, le convenzioni architetturali, le librerie e i requisiti indicati in queste linee guida.",
        "- Il PLANNER deve strutturare la scomposizione e i requisiti basandosi su questo stack.",
        "- Il CODER deve implementare usando unicamente gli strumenti e le tecnologie specificate.",
        "- Il CRITIC deve verificare la piena conformità dell'applicazione a queste linee guida di progetto.",
      ].join("\n");

      ctx?.ui?.notify?.(`📋 [Trio] Linee guida attive caricate nel contesto: ${basename(g.path)}`, "info");
    }

    // 2. Inietta la direttiva di ruolo pendente (/planner, /coder, /critic)
    if (state.pendingDirective) {
      if (combined) combined += "\n\n";
      combined += state.pendingDirective;
      state.pendingDirective = null;
    }

    if (!combined) return;

    return {
      message: {
        customType: "lc-trio-role",
        content: `\n\n${combined}`,
        display: false,
      },
    };
  });

  // Intercept nonsensical test executions (e.g. bash index.html or node index.html)
  pi.on("tool_call", async (event: any, ctx: any) => {
    const toolName = event?.toolName || event?.name;
    const input = event?.input ?? event?.args;
    if (toolName === "bash" || toolName === "ShellSession") {
      const cmd = (input?.command ?? "").trim();
      const lower = cmd.toLowerCase();
      // Match patterns like: bash index.html, sh index.html, node index.html, ./index.html
      const nonExec = lower.match(/^(?:(?:bash|sh|node)\s+|(?:\.\/))([^;&|]+\.(?:html|htm|css|json|sql|xml|txt|md))\b/);
      if (nonExec) {
        const target = nonExec[1];
        const ext = target.split(".").pop() || "file";
        const isNode = lower.startsWith("node");
        const reason = isNode
          ? `[PALETTO TESTER BLOCCANTE] Il comando "${cmd}" è stato respinto perché Node.js NON può eseguire file .${ext} con markup HTML!\n` +
            `COME TESTARE CORRETTAMENTE:\n` +
            `- Per testare grafica, DOM o Canvas: esegui l'Audit Statico del codice HTML/JS o usa 'BrowserNavigate http://localhost:8000/${target}'.\n` +
            `- Per testare funzioni logiche in Node: estrai SOLO la logica pura matematica (senza DOM o Canvas) con 'node -e "..."'.\n` +
            `- NON ripetere comandi 'node ${target}'.`
          : `[PALETTO TESTER BLOCCANTE] Il comando "${cmd}" è stato respinto perché i file .${ext} non sono script eseguibili da bash!\n` +
            `COME TESTARE CORRETTAMENTE:\n` +
            `- Per HTML/JS Frontend: esegui l'Audit Statico del file HTML/JS oppure usa 'BrowserNavigate http://localhost:8000/${target}'.\n` +
            `- NON ripetere comandi bash su file .${ext}.`;
        ctx.ui?.notify?.(reason, "warning");
        return { block: true, reason };
      }

      // Blocco per ng test senza flag headless (evita blocco del terminale in attesa di browser grafico)
      if (lower.startsWith("ng test") || lower.includes(" ng test")) {
        if (!lower.includes("--watch=false") && !lower.includes("--no-watch")) {
          const reason = `[PALETTO TESTER BLOCCANTE] Il comando "${cmd}" avvia i test Angular in modalità interattiva continua (watch) e bloccherà il processo!\n` +
            `COME TESTARE CORRETTAMENTE:\n` +
            `- Aggiungi i flag headless obbligatori: 'ng test --watch=false --browsers=ChromeHeadlessNoSandbox' (oppure usa 'npx vitest run').`;
          ctx.ui?.notify?.(reason, "warning");
          return { block: true, reason };
        }
      }
    }
  });

  // Intercept and guide on DOM/Canvas test failures in Node.js CLI
  pi.on("tool_result", async (event: any, ctx: any) => {
    const toolName = String(event?.toolName || event?.name || "").toLowerCase();
    if (toolName !== "bash" && toolName !== "shellsession") return;

    const content = Array.isArray(event?.content) ? event.content : [];
    const text = content
      .filter((c: any) => c?.type === "text")
      .map((c: any) => c.text ?? "")
      .join("\n");

    if (!text) return;

    // Detect attempts to run DOM/Canvas code in Node.js CLI
    const domMatch =
      text.match(/ReferenceError:\s*(document|window|HTMLCanvasElement|HTMLElement|navigator|location|Image)\s*is not defined/i) ||
      text.match(/TypeError:\s*.*getContext is not a function/i);

    if (domMatch) {
      const missing = domMatch[1] || "DOM/Canvas";
      const guidance = [
        "",
        `⚠️ [GUIDA CRITIC / SANITY CHECK]: Il comando di test è fallito con: "${domMatch[0]}".`,
        `Node.js è un ambiente di backend SENZA rendering grafico: '${missing}' NON esiste in Node CLI.`,
        `ISTRUZIONI OPERATIVE:`,
        `1. NON creare mock complessi di document/window/canvas in Node.js.`,
        `2. Questo è un errore dell'AMBIENTE DI TEST, NON del codice di produzione! L'applicazione può essere già del tutto funzionante.`,
        `3. Esegui subito l'AUDIT STATICO sul file sorgente:`,
        `   - Verifica corrispondenza ID HTML e riferimenti JS (getElementById).`,
        `   - Verifica binding controlli ed eventi (tasti freccia/WASD, bottoni).`,
        `   - Verifica tag <canvas>, dimensioni e avvio del game loop.`,
        `4. Se l'Audit Statico conferma che i requisiti del piano sono soddisfatti e non ci sono errori di sintassi, emetti: VERDICT: APPROVATO. Non insistere a testare il canvas in Node.`,
      ].join("\n");

      ctx?.ui?.notify?.(
        `[Trio Critic] Rilevato test DOM in Node (${missing}). Inserita guida correttiva.`,
        "warning",
      );

      return {
        content: [
          ...content,
          { type: "text", text: guidance },
        ],
      };
    }
  });

  // Monitor assistant response on turn_end to extract verdict and manage loop
  pi.on("turn_end", async (event: any, ctx: any) => {
    const message = event?.message;
    if (!message || message.role !== "assistant") return;

    const content = Array.isArray(message.content) ? message.content : [];
    const text = content
      .filter((c: any) => c?.type === "text")
      .map((c: any) => c.text ?? "")
      .join("\n");

    const upper = text.toUpperCase();

    if (upper.includes("VERDICT: APPROVATO") || upper.includes("VERDICT: APPROVE")) {
      // Controlla se è un'approvazione di singolo sotto-task / milestone
      const subtaskMatch = text.match(/VERDICT:\s*APPROVATO\s*\((?:Subtask|Sotto-task|Milestone)\s*([^)]+)\)/i);
      if (subtaskMatch) {
        const milestoneName = subtaskMatch[1].trim();
        state.lastVerdict = `APPROVATO (${milestoneName})`;
        updateWidget(ctx);
        ctx.ui?.notify?.(
          `✓ [Trio] Milestone ${milestoneName} APPROVATA dal Critic! Passaggio al Coder per il prossimo sotto-task.`,
          "info",
        );
        state.activeRole = "coder";
        state.pendingDirective = `## RUOLO ATTIVO: CODER\nIl Critic ha APPROVATO con successo il sotto-task (${milestoneName}). Procedi ORA con l'implementazione del SOTTO-TASK SUCCESSIVO definito nel piano del Planner.`;
        return;
      }

      state.lastVerdict = "APPROVATO";
      updateWidget(ctx);
      ctx.ui?.notify?.(
        `✓ [Trio] Verdetto Critic: APPROVATO al Round ${state.round}! Task completato con successo.`,
        "info",
      );
      state.activeRole = "idle";
    } else if (upper.includes("VERDICT: DA CORREGGERE") || upper.includes("VERDICT: CORREGGERE") || upper.includes("VERDICT: REJECT")) {
      state.lastVerdict = "DA CORREGGERE";
      if (state.round >= state.maxRounds) {
        updateWidget(ctx);
        ctx.ui?.notify?.(
          `⚠ [Trio] Raggiunta la soglia massima di ${state.maxRounds} round di iterazione. Il loop si ferma come da criteri di stop.`,
          "warning",
        );
        state.activeRole = "idle";
      } else {
        state.round += 1;
        state.activeRole = "coder";
        updateWidget(ctx);
        ctx.ui?.notify?.(
          `↺ [Trio] Verdetto Critic: DA CORREGGERE. Passaggio a Round ${state.round}/${state.maxRounds} (Ruolo: CODER).`,
          "info",
        );
      }
    }
  });

  pi.on("session_start", async (_event: any, ctx: any) => {
    state.round = 1;
    state.activeRole = "idle";
    state.lastVerdict = null;
    state.pendingDirective = null;
    guidelinesInjected = false;
    updateWidget(ctx);
  });
}
