import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { appendFileSync, existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { homedir } from "node:os";

/**
 * ============================================================================
 * ESTENSIONE DI OSSERVABILITÀ E SONDA DIAGNOSTICA PER LITTLE-CODER
 * ============================================================================
 * 
 * MOTIVAZIONE ARCHITETTURALE E SCOPO:
 * Questa estensione implementa le due sonde richieste per il monitoraggio e il
 * miglioramento continuo dei modelli LLM locali (llama.cpp, ROCm, Qwen, ecc.):
 * 
 * 1. SONDA TOOL IN KO (Tool Failures Probe):
 *    Intercetta ogni tentativo dell'LLM di invocare un tool che si conclude con un
 *    fallimento (isError: true, rifiuti da guardrail come write-guard o permission-gate,
 *    stringhe non trovate in edit, comandi bash falliti, parametri errati o tool sconosciuti).
 *    Salva i dettagli strutturati in `logs/tool_failures.jsonl` e in un log leggibile
 *    `logs/tool_failures.log`, arricchendoli con una classificazione automatica e con
 *    un suggerimento di miglioramento delle skills per guidare l'LLM alla corretta invocazione.
 * 
 * 2. SONDA TROPPI TURNI E RIMPALLI (Excessive Turns & Ping-Pong Probe):
 *    Monitora quanti turni l'LLM impiega per evadere un singolo compito assegnato dall'utente
 *    (da `before_agent_start` ad `agent_end`). Se il numero di turni supera la soglia di
 *    sicurezza (default 5 turni, configurabile con LITTLE_CODER_EXCESSIVE_TURNS_THRESHOLD)
 *    oppure se si verificano loop ripetuti (es. 2+ tentativi di edit falliti sullo stesso file),
 *    compila una cronistoria completa dell'incastro in `logs/excessive_turns.jsonl` e
 *    `logs/excessive_turns.log` con diagnosi del punto di stallo e raccomandazioni per nuove skills.
 * 
 * Integrità e sicurezza:
 * - Le operazioni di scrittura nei log sono non-bloccanti e racchiuse in blocchi try/catch
 *   resilienti per non interrompere mai il flusso principale dell'agente.
 * - Rispetta i percorsi di configurazione dell'utente o applica fallback su ~/.config/little-coder/.
 * ============================================================================
 */

interface ToolFailureRecord {
  timestamp: string;
  session_id: string;
  cwd: string;
  turn: number;
  user_task_excerpt: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  error_message: string;
  error_category: string;
  skill_improvement_recommendation: string;
}

interface TurnActionSummary {
  turn: number;
  timestamp: string;
  tool_calls: Array<{
    name: string;
    args: Record<string, unknown>;
    is_error: boolean;
    error_detail?: string;
  }>;
}

interface ExcessiveTurnsRecord {
  timestamp: string;
  session_id: string;
  cwd: string;
  user_task: string;
  total_turns: number;
  threshold: number;
  trigger_reason: string;
  timeline: TurnActionSummary[];
  stuck_point_diagnosis: string;
  skills_help_recommendation: string;
  ko_packet?: {
    verdict?: string;
    failed_check?: string;
    location?: string;
    root_cause?: string;
    exact_remediation?: string;
    do_not_touch?: string;
  };
}

// ---------------------------------------------------------------------------
// Risoluzione percorsi di log con fallback di sicurezza
// ---------------------------------------------------------------------------
export function getLogPaths(cwd: string) {
  let logDir = join(cwd, "logs");
  try {
    if (!existsSync(logDir)) {
      mkdirSync(logDir, { recursive: true });
    }
  } catch {
    // Se la cartella cwd non è scrivibile (es. permessi limitati), usa ~/.config/little-coder/logs
    const fallbackBase = join(homedir(), ".config", "little-coder", "logs");
    try {
      if (!existsSync(fallbackBase)) mkdirSync(fallbackBase, { recursive: true });
      logDir = fallbackBase;
    } catch {
      logDir = cwd;
    }
  }

  const toolFailuresJsonl = process.env.LITTLE_CODER_TOOL_FAILURES_LOG || join(logDir, "tool_failures.jsonl");
  const toolFailuresReadable = join(logDir, "tool_failures.log");
  const excessiveTurnsJsonl = process.env.LITTLE_CODER_EXCESSIVE_TURNS_LOG || join(logDir, "excessive_turns.jsonl");
  const excessiveTurnsReadable = join(logDir, "excessive_turns.log");

  return {
    logDir,
    toolFailuresJsonl,
    toolFailuresReadable,
    excessiveTurnsJsonl,
    excessiveTurnsReadable,
  };
}

// Scrittura sicura in append su file
export function safeAppend(filePath: string, text: string): void {
  try {
    const parent = dirname(filePath);
    if (!existsSync(parent)) {
      mkdirSync(parent, { recursive: true });
    }
    appendFileSync(filePath, text, "utf-8");
  } catch (err) {
    // Non bloccare mai l'esecuzione dell'agente se la scrittura log fallisce
  }
}

// ---------------------------------------------------------------------------
// Diagnostica e classificazione euristica dell'errore del tool
// ---------------------------------------------------------------------------
export function classifyToolError(
  toolName: string,
  args: Record<string, unknown>,
  errorText: string
): { category: string; recommendation: string } {
  const errLower = errorText.toLowerCase();
  const nameLower = toolName.toLowerCase();

  // 1. Violazione Write su file esistente
  if (nameLower === "write" && (errLower.includes("already exists") || errLower.includes("refused"))) {
    return {
      category: "WRITE_ON_EXISTING_FILE",
      recommendation:
        "L'LLM ha tentato di usare 'write' per sovrascrivere un file esistente. " +
        "Rafforzare la skill 'edit-guidance': sui file esistenti usare sempre 'edit' per modifiche chirurgiche (max 10-30 righe)."
    };
  }

  // 2. Edit mismatch / String not found / No changes made
  if (nameLower === "edit") {
    if (errLower.includes("string not found") || errLower.includes("not found")) {
      return {
        category: "EDIT_STRING_NOT_FOUND",
        recommendation:
          "La stringa cercata in 'oldText' non corrisponde esattamente al contenuto su disco (disallineamento di spazi o CRLF). " +
          "Istruire il modello a eseguire subito un 'read' mirato con limit/offset sulle righe dell'errore prima di riprovare l'edit."
      };
    }
    if (errLower.includes("no changes made") || errLower.includes("identical content")) {
      return {
        category: "EDIT_NOOP_IDENTICAL_CONTENT",
        recommendation:
          "L'LLM ha tentato una modifica no-op con 'oldText' identico a 'newText'. " +
          "La guardia ha bloccato la chiamata. Ricordare all'LLM che 'oldText !== newText' è un'invariante assoluta."
      };
    }
    if (errLower.includes("hadn't read") || errLower.includes("read first")) {
      return {
        category: "READ_BEFORE_EDIT_VIOLATION",
        recommendation:
          "L'LLM ha provato a modificare un file senza prima averlo letto nella sessione corrente. " +
          "Imporre la regola 'read-first' prima di qualsiasi operazione di modifica con 'edit'."
      };
    }
    if (errLower.includes("too large") || errLower.includes("whole file")) {
      return {
        category: "EDIT_OVERSIZED_CHUNK",
        recommendation:
          "L'LLM ha tentato di sostituire un intero file o un blocco eccessivo (>100 righe) dentro 'edit'. " +
          "Rafforzare la Stone Rule: eseguire solo modifiche chirurgiche di 10-30 righe spezzettando in più elementi di edits[]."
      };
    }
  }

  // 3. Comandi Shell Bash
  if (nameLower === "bash" || nameLower === "shellsession" || nameLower === "shellstart") {
    const cmd = String(args.command ?? "");
    // Spazi nei percorsi non quotati: es. cd /path/con spazi fallisce con 'troppi argomenti' / 'too many arguments'
    if (errLower.includes("troppi argomenti") || errLower.includes("too many arguments")) {
      return {
        category: "UNQUOTED_PATH_WITH_SPACES",
        recommendation:
          "Il comando shell (es. 'cd' o 'cat') è fallito con 'troppi argomenti' perché il percorso contiene spazi e non è racchiuso tra doppi apici (\"...\"). " +
          "Inoltre, in Little-Coder la directory di lavoro (CWD) è già posizionata nella radice del progetto, quindi 'cd' non è necessario. Se si fa riferimento a percorsi con spazi, racchiuderli sempre tra doppi apici."
      };
    }

    // Tentativo di patchare o modificare file sorgente tramite script Python (/tmp/fix*.py o replace inline)
    if ((cmd.includes("python") || cmd.includes("python3")) && (cmd.includes("fix") || cmd.includes("/tmp/") || cmd.includes("replace") || errLower.includes("assertionerror"))) {
      return {
        category: "SCRIPT_PATCHING_FORBIDDEN",
        recommendation:
          "L'LLM ha tentato di modificare file sorgente usando script Python ausiliari anziché il tool dedicato. " +
          "VIETATO MODIFICARE IL CODICE CON SCRIPT: usare ESCLUSIVAMENTE il tool nativo 'edit' per eseguire modifiche chirurgiche ai file del repository."
      };
    }

    if (cmd.includes("python3") && (errLower.includes("command not found") || (errLower.includes("127") && errLower.includes("not found")))) {
      return {
        category: "WINDOWS_PYTHON3_NOT_FOUND",
        recommendation:
          "L'LLM ha invocato 'python3' su sistema host Windows dove l'eseguibile registrato è 'python'. " +
          "Rafforzare la regola Windows: su Windows l'interprete è 'python' (senza il 3)."
      };
    }
    if (cmd.includes("sed -i")) {
      return {
        category: "WINDOWS_SED_UNSUPPORTED",
        recommendation:
          "L'LLM ha tentato di usare 'sed -i' che fallisce o corrompe i file con fine riga Windows CRLF. " +
          "Usare il tool nativo 'edit' o un one-liner Node.js via bash."
      };
    }
    if (errLower.includes("is not in safe_prefixes") || errLower.includes("permission denied") || errLower.includes("not allowed")) {
      return {
        category: "SHELL_PERMISSION_GATED",
        recommendation:
          "Il comando shell è stato bloccato dal permission-gate (whitelist comandi di sicurezza). " +
          "Se il comando è sicuro (es. strumenti di build o test), estendere la whitelist in LITTLE_CODER_BASH_ALLOW."
      };
    }
    if (errLower.includes("shell redirection") || errLower.includes("redirect into files") || (errLower.includes("writes to") && errLower.includes("redirection"))) {
      return {
        category: "SHELL_REDIRECTION_BLOCKED",
        recommendation:
          "L'LLM ha tentato di usare la redirezione shell (>, >>, cat << EOF). La shell whitelist blocca le scritture arbitrarie su file. " +
          "Usare SEMPRE il tool 'write' per creare nuovi file e 'edit' per modificare file esistenti — non redirezionare mai su file."
      };
    }
    if (errLower.includes("node -e") || errLower.includes("python -c") || errLower.includes("runs code written on the command line")) {
      return {
        category: "SHELL_INLINE_INTERPRETER_BLOCKED",
        recommendation:
          "L'LLM ha tentato di eseguire codice inline con 'node -e' o 'python -c'. La whitelist di sicurezza blocca il codice inline da riga di comando. " +
          "Scrivere sempre uno script fisico con 'write' ed eseguirlo con 'node script.mjs' o 'python3 script.py', oppure usare i tool nativi (BrowserNavigate, read, edit)."
      };
    }
    if ((errLower.includes("/proc/") && errLower.includes("pipe:")) || (cmd.includes("<(") && errLower.includes("enoent"))) {
      return {
        category: "SHELL_PROCESS_SUBSTITUTION_BROKEN",
        recommendation:
          "L'LLM ha usato la process substitution bash '<(...) ' che fallisce su Node.js/interpreti con errore 'ENOENT /proc/fd/pipe:*'. " +
          "Scrivere sempre lo script o file di test su disco con 'write' prima di eseguirlo."
      };
    }
    if (cmd.includes("kill -9") || cmd.includes("killall")) {
      return {
        category: "WINDOWS_UNIX_KILL_COMMAND",
        recommendation:
          "L'LLM ha tentato di usare 'kill -9' su Windows. " +
          "Usare il one-liner PowerShell per terminare il processo sulla porta: Stop-Process -Id (Get-NetTCPConnection...)."
      };
    }
    if (errLower.includes("exit code") || errLower.includes("compilation error") || errLower.includes("cannot find symbol")) {
      return {
        category: "BUILD_OR_TEST_COMPILATION_ERROR",
        recommendation:
          "Errore durante compilazione o test del codice. " +
          "Suggerire all'LLM di ispezionare il repository con 'grep' per trovare esempi di classi e DTO compatibili prima di ritentare modifiche."
      };
    }
  }

  // 4. File o Directory non trovata
  if (errLower.includes("no such file") || errLower.includes("filenotfound")) {
    return {
      category: "FILE_OR_DIRECTORY_NOT_FOUND",
      recommendation:
        "L'LLM ha passato un percorso inesistente. " +
        "Suggerire l'uso preventivo di 'glob' o 'read' con percorsi assoluti verificati prima di operare."
    };
  }

  // 5. Tool sconosciuto o errore di schema
  if (errLower.includes("unknown tool") || errLower.includes("is not recognized") || errLower.includes("no tool named")) {
    return {
      category: "UNKNOWN_TOOL_HALLUCINATION",
      recommendation:
        `L'LLM ha allucinato un tool non esistente ('${toolName}'). ` +
        "Rafforzare la lista dei tool ammessi in AGENTS.md e nel file master delle skills."
    };
  }

  return {
    category: "GENERIC_TOOL_ERROR",
    recommendation: "Esaminare il messaggio d'errore e fornire una regola di contesto o esempio nei protocolli di supporto."
  };
}

// ---------------------------------------------------------------------------
// Diagnosi del punto di incastro per rimpalli eccessivi
// ---------------------------------------------------------------------------
export function diagnoseStuckPoint(
  userTask: string,
  timeline: TurnActionSummary[]
): { diagnosis: string; recommendation: string } {
  let editFails = 0;
  let bashFails = 0;
  const toolFreq: Record<string, number> = {};
  const editedFiles = new Set<string>();

  for (const t of timeline) {
    for (const call of t.tool_calls) {
      toolFreq[call.name] = (toolFreq[call.name] || 0) + 1;
      if (call.name === "edit") {
        const p = String(call.args.path ?? "");
        if (p) editedFiles.add(p);
        if (call.is_error) editFails++;
      }
      if ((call.name === "bash" || call.name === "shellsession") && call.is_error) {
        bashFails++;
      }
    }
  }

  if (editFails >= 2) {
    return {
      diagnosis: `Loop di modifica concentrato su 'edit' (${editFails} fallimenti di matching/sostituzione su ${editedFiles.size} file). L'LLM continua a ritentare edit senza risincronizzare il file.`,
      recommendation: "Imporre protocollo rigido: dopo 1 solo fallimento di edit, obbligare l'LLM a un 'read' mirato con line numbers per riallineare gli spazi prima di qualsiasi nuovo edit."
    };
  }

  if (bashFails >= 2) {
    return {
      diagnosis: `Loop di comandi shell falliti (${bashFails} errori di compilazione/test). L'LLM esegue fix a tentativi senza isolare la causa radice.`,
      recommendation: "Attivare il ruolo Critic con Audit Statico preventivo: fermare le compilazioni ripetute e consultare la struttura del codice o le referenze del repository tramite 'grep'."
    };
  }

  if ((toolFreq["read"] || 0) >= 4 && (toolFreq["edit"] || 0) === 0) {
    return {
      diagnosis: `Over-deliberation ed esplorazione prolungata (${toolFreq["read"]} letture di file senza alcuna implementazione). L'agente si perde nella lettura del repository.`,
      recommendation: "Applicare la 'Regola Anti-Over-Deliberation': massimo 2-3 letture per task, passare immediatamente all'implementazione o alla scomposizione del piano con /planner."
    };
  }

  return {
    diagnosis: `Rimpallo esteso su ${timeline.length} turni con interazione eterogenea di tool senza convergenza verso la risposta finale.`,
    recommendation: "Scomporre il task utente con /planner in sotto-task atomici (Milestones), verificando ciascuna parte singolarmente."
  };
}

// ---------------------------------------------------------------------------
// Registrazione su file di log (JSONL + Leggibile)
// ---------------------------------------------------------------------------
function logToolFailureToFile(cwd: string, record: ToolFailureRecord): void {
  const paths = getLogPaths(cwd);

  // 1. Append formato strutturato JSONL
  const jsonLine = JSON.stringify(record) + "\n";
  safeAppend(paths.toolFailuresJsonl, jsonLine);

  // 2. Append formato leggibile formattato
  const readableBlock = [
    `================================================================================`,
    `🔴 [TOOL KO DETECTED] ${record.timestamp} | Turno: ${record.turn}`,
    `--------------------------------------------------------------------------------`,
    `Tool Invocato: ${record.tool_name}`,
    `Categoria:     ${record.error_category}`,
    `Task Utente:   ${record.user_task_excerpt}`,
    `Argomenti:     ${JSON.stringify(record.arguments, null, 2)}`,
    `Errore:        ${record.error_message}`,
    `💡 Suggerimento Miglioramento Skill:`,
    `   ${record.skill_improvement_recommendation}`,
    `================================================================================\n\n`
  ].join("\n");
  safeAppend(paths.toolFailuresReadable, readableBlock);
}

function logExcessiveTurnsToFile(cwd: string, record: ExcessiveTurnsRecord): void {
  const paths = getLogPaths(cwd);

  // 1. Append formato strutturato JSONL
  const jsonLine = JSON.stringify(record) + "\n";
  safeAppend(paths.excessiveTurnsJsonl, jsonLine);

  // 2. Append formato leggibile formattato
  const timelineText = record.timeline
    .map((t) => {
      const toolSummaries = t.tool_calls.map((tc) => {
        const status = tc.is_error ? "❌ KO" : "✔ OK";
        const err = tc.error_detail ? ` (${tc.error_detail.slice(0, 100)}...)` : "";
        return `     • ${tc.name} [${status}]${err}`;
      });
      return `   [Turno ${t.turn} - ${t.timestamp}]\n${toolSummaries.join("\n") || "     (Nessuna chiamata a tool - solo generazione testo)"}`;
    })
    .join("\n");

  let koBlock = "";
  if (record.ko_packet) {
    koBlock = [
      `--------------------------------------------------------------------------------`,
      `📦 CRITICAL KO_PACKET RILEVATO:`,
      `   Verdict:           ${record.ko_packet.verdict || "KO_RETRY"}`,
      `   Failed Check:      ${record.ko_packet.failed_check || "N/A"}`,
      `   Location:          ${record.ko_packet.location || "N/A"}`,
      `   Root Cause:        ${record.ko_packet.root_cause || "N/A"}`,
      `   Exact Remediation: ${record.ko_packet.exact_remediation || "N/A"}`,
      record.ko_packet.do_not_touch ? `   Do Not Touch:      ${record.ko_packet.do_not_touch}` : ""
    ].filter(Boolean).join("\n") + "\n";
  }

  const readableBlock = [
    `################################################################################`,
    `⚠️ [TROPPI TURNI / RIMPALLO RILEVATO] ${record.timestamp}`,
    `################################################################################`,
    `Task Utente:       ${record.user_task}`,
    `Turni Effettuati:  ${record.total_turns} (Soglia Allerta: ${record.threshold})`,
    `Motivo Trigger:    ${record.trigger_reason}`,
    `Cartella Cwd:      ${record.cwd}`,
    `--------------------------------------------------------------------------------`,
    `CRONISTORIA DETTAGLIATA TURNI:`,
    timelineText,
    koBlock ? koBlock.trimEnd() : "",
    `--------------------------------------------------------------------------------`,
    `🔍 DIAGNOSI PUNTO DI INCASTRO:`,
    `   ${record.stuck_point_diagnosis}`,
    `💡 RACCOMANDAZIONE SKILLS & INTERVENTO:`,
    `   ${record.skills_help_recommendation}`,
    `################################################################################\n\n`
  ].filter(Boolean).join("\n");
  safeAppend(paths.excessiveTurnsReadable, readableBlock);
}

// ---------------------------------------------------------------------------
// Entrypoint Estensione Pi
// ---------------------------------------------------------------------------
export default function (pi: ExtensionAPI) {
  let sessionId = "session-" + Date.now();
  let currentPrompt = "";
  let turnNumber = 0;
  let activeTurnActions: TurnActionSummary = { turn: 0, timestamp: "", tool_calls: [] };
  const taskTimeline: TurnActionSummary[] = [];

  // Statistiche per sessione attiva
  let totalToolFailuresInSession = 0;
  let totalExcessiveTurnEvents = 0;
  let lastFailure: ToolFailureRecord | null = null;
  let lastKoPacket: {
    verdict?: string;
    failed_check?: string;
    location?: string;
    root_cause?: string;
    exact_remediation?: string;
    do_not_touch?: string;
  } | null = null;

  // Soglia di allerta turni configurabile da env (default 5)
  function getTurnThreshold(): number {
    const raw = process.env.LITTLE_CODER_EXCESSIVE_TURNS_THRESHOLD;
    if (raw) {
      const n = parseInt(raw, 10);
      if (Number.isFinite(n) && n > 0) return n;
    }
    return 10;
  }

  // 1. Inizio nuova sessione
  pi.on("session_start", async (_event, ctx) => {
    sessionId = "session-" + Date.now();
    turnNumber = 0;
    taskTimeline.length = 0;
    totalToolFailuresInSession = 0;
    totalExcessiveTurnEvents = 0;
    lastFailure = null;
  });

  // 2. Inizio nuovo compito utente (prompt)
  pi.on("before_agent_start", async (event) => {
    currentPrompt = String((event as any).prompt ?? "").trim();
    turnNumber = 0;
    taskTimeline.length = 0;
  });

  // 3. Inizio di ciascun turno del modello
  pi.on("turn_start", async (_event, ctx) => {
    turnNumber++;
    activeTurnActions = {
      turn: turnNumber,
      timestamp: new Date().toISOString(),
      tool_calls: []
    };
  });

  // 4. Intercettazione preventiva esecuzione tool (cattura input e blocchi dei guardrail)
  pi.on("tool_call", async (event, ctx) => {
    const name = String((event as any).toolName ?? "");
    const input = (((event as any).input ?? {}) as Record<string, unknown>);
    // Registra come placeholder nell'azione del turno
    activeTurnActions.tool_calls.push({
      name,
      args: input,
      is_error: false
    });
  });

  // 5. Intercettazione esito tool (Sonda 1: Tool in KO)
  pi.on("tool_result", async (event, ctx) => {
    const name = String((event as any).toolName ?? (event as any).name ?? "tool");
    const input = (((event as any).input ?? {}) as Record<string, unknown>);
    const isError = Boolean((event as any).isError);

    // Estrazione del testo dell'output/errore
    const content = (event as any).content;
    let textResult = "";
    if (Array.isArray(content)) {
      textResult = content.map((c: any) => (typeof c === "string" ? c : c?.text ?? "")).join(" ");
    } else {
      textResult = String(content ?? "");
    }

    // L'euristica sui messaggi d'errore vale per TUTTI i tool (qualsiasi KO deve
    // essere registrato), ma cerca le firme solo nell'INIZIO dell'output: i
    // messaggi di guardrail/errore stanno sempre all'inizio del risultato, mentre
    // il contenuto di un file letto con successo può contenerli a metà documento.
    const outputHead = textResult.slice(0, 200);
    const hasErrorSign =
      isError ||
      outputHead.includes("Write refused") ||
      outputHead.includes("No changes made") ||
      outputHead.includes("identical content") ||
      outputHead.includes("String not found") ||
      outputHead.includes("is not in SAFE_PREFIXES") ||
      outputHead.includes("command not found") ||
      outputHead.includes("hadn't read") ||
      outputHead.includes("read first");

    // Aggiorna l'azione del turno corrente
    const currentCall = activeTurnActions.tool_calls.find((c) => c.name === name) || {
      name,
      args: input,
      is_error: false
    };
    currentCall.is_error = hasErrorSign;
    if (hasErrorSign) {
      currentCall.error_detail = textResult.slice(0, 300);
    }

    // Se il tool è andato in KO, registra immediatamente nella Sonda Tool KO!
    if (hasErrorSign) {
      totalToolFailuresInSession++;
      const { category, recommendation } = classifyToolError(name, input, textResult);
      const cwd = (ctx as any)?.cwd || process.cwd();

      const record: ToolFailureRecord = {
        timestamp: new Date().toISOString(),
        session_id: sessionId,
        cwd,
        turn: turnNumber,
        user_task_excerpt: currentPrompt.slice(0, 150),
        tool_name: name,
        arguments: input,
        error_message: textResult.slice(0, 1000),
        error_category: category,
        skill_improvement_recommendation: recommendation
      };

      lastFailure = record;
      logToolFailureToFile(cwd, record);

      try {
        (ctx as any).ui?.notify?.(
          `Sonda KO: Registrato errore su tool '${name}' (${category}) in logs/tool_failures.log`,
          "warning"
        );
      } catch {
        // UI non attiva in modalità headless
      }
    }
  });

  // 6. Fine del singolo turno
  pi.on("turn_end", async (event, ctx) => {
    taskTimeline.push({ ...activeTurnActions });

    // Intercetta eventuale payload KO_PACKET o KO_RETRY emesso dal ruolo Critical
    const msg = (event as any)?.message;
    let text = "";
    if (msg) {
      const content = msg.content;
      if (typeof content === "string") text = content;
      else if (Array.isArray(content)) {
        text = content.filter((c: any) => c?.type === "text").map((c: any) => c.text).join("\n");
      }
    }
    if (text && (text.includes("KO_RETRY") || text.includes("FAILED CHECK"))) {
      const fc = text.match(/(?:FAILED CHECK|Failed Check):\s*([^\n]+)/i);
      const loc = text.match(/(?:LOCATION|Location):\s*([^\n]+)/i);
      const rc = text.match(/(?:ROOT CAUSE|Root Cause):\s*([^\n]+)/i);
      const rem = text.match(/(?:EXACT REMEDIATION|Exact Remediation)(?: FOR DEVELOPER)?:\s*([^\n]+)/i);
      const dnt = text.match(/(?:MUST NOT BE TOUCHED|DO NOT TOUCH|Working code):\s*([^\n]+)/i);
      if (fc || rc) {
        lastKoPacket = {
          verdict: "KO_RETRY",
          failed_check: fc ? fc[1].trim() : "",
          location: loc ? loc[1].trim() : "",
          root_cause: rc ? rc[1].trim() : "",
          exact_remediation: rem ? rem[1].trim() : "",
          do_not_touch: dnt ? dnt[1].trim() : ""
        };
      }
    }
  });

  // 7. Fine dell'intero compito utente (Sonda 2: Troppi Turni / Rimpalli)
  pi.on("agent_end", async (_event, ctx) => {
    const threshold = getTurnThreshold();
    const cwd = (ctx as any)?.cwd || process.cwd();

    // Rileva condizioni di rimpallo o eccesso: la sola lunghezza del task non basta,
    // serve almeno un errore di tool nella timeline (task di ricerca multi-file
    // con tutti i tool OK non è un rimpallo).
    let totalToolErrors = 0;
    for (const t of taskTimeline) {
      for (const c of t.tool_calls) {
        if (c.is_error) totalToolErrors++;
      }
    }
    const isExceeded = turnNumber >= threshold && totalToolErrors > 0;

    // Rileva loop di edit falliti consecutivi
    let consecutiveEditKOs = 0;
    let maxConsecutiveEditKOs = 0;
    for (const t of taskTimeline) {
      for (const c of t.tool_calls) {
        if (c.name === "edit" && c.is_error) {
          consecutiveEditKOs++;
          if (consecutiveEditKOs > maxConsecutiveEditKOs) maxConsecutiveEditKOs = consecutiveEditKOs;
        } else if (c.name === "edit" && !c.is_error) {
          consecutiveEditKOs = 0;
        }
      }
    }
    const isEditLoop = maxConsecutiveEditKOs >= 2;
    const isKoRetryLoop = Boolean(lastKoPacket && turnNumber >= 2);

    if (isExceeded || isEditLoop || isKoRetryLoop) {
      totalExcessiveTurnEvents++;
      const triggerReason = isKoRetryLoop
        ? `CRITICAL KO_RETRY LOOP: Rilevato verdetto KO con ${turnNumber} turni.`
        : isEditLoop
        ? `LOOP DI EDIT CONSECUTIVI: ${maxConsecutiveEditKOs} fallimenti su edit nello stesso task.`
        : `TROPPI TURNI: ${turnNumber} turni eseguiti (superata la soglia di sicurezza di ${threshold}).`;

      const { diagnosis, recommendation } = diagnoseStuckPoint(currentPrompt, taskTimeline);

      const excessiveRecord: ExcessiveTurnsRecord = {
        timestamp: new Date().toISOString(),
        session_id: sessionId,
        cwd,
        user_task: currentPrompt || "(Task vuoto o interazione slash command)",
        total_turns: turnNumber,
        threshold,
        trigger_reason: triggerReason,
        timeline: [...taskTimeline],
        stuck_point_diagnosis: lastKoPacket?.root_cause || diagnosis,
        skills_help_recommendation: lastKoPacket?.exact_remediation || recommendation,
        ...(lastKoPacket ? { ko_packet: lastKoPacket } : {})
      };

      logExcessiveTurnsToFile(cwd, excessiveRecord);

      try {
        (ctx as any).ui?.notify?.(
          `⚡ Sonda Rimpalli: Task evaso con ${turnNumber} turni. Dettagli registrati in logs/excessive_turns.log`,
          "info"
        );
      } catch {
        // UI non attiva
      }
    }
  });

  // 8. Comando TUI/CLI: /diagnostics o /probe per ispezione istantanea e reset
  const probeHandler = async (_args: string, ctx: any) => {
    const rawArg = (_args || "").trim().toLowerCase();
    const cwd = ctx?.cwd || process.cwd();
    const paths = getLogPaths(cwd);
    const threshold = getTurnThreshold();

    if (rawArg === "reset" || rawArg === "clear" || rawArg === "--reset" || rawArg === "-r") {
      // 1. Resetta contatori in-memory della sessione
      totalToolFailuresInSession = 0;
      totalExcessiveTurnEvents = 0;
      turnNumber = 0;
      taskTimeline.length = 0;
      lastFailure = null;

      // 2. Resetta e svuota i file di log su disco
      const clearedFiles: string[] = [];
      const logFiles = [
        paths.toolFailuresJsonl,
        paths.toolFailuresReadable,
        paths.excessiveTurnsJsonl,
        paths.excessiveTurnsReadable
      ];

      for (const f of logFiles) {
        try {
          if (existsSync(f)) {
            writeFileSync(f, "", "utf-8");
            clearedFiles.push(f);
          }
        } catch {
          // Ignora errori di accesso al file
        }
      }

      const resetSummary = [
        "╔════════════════════════════════════════════════════════════════════════════════╗",
        "║            🧹 LITTLE-CODER — RESET SONDE DI OSSERVABILITÀ EFFETTUATO          ║",
        "╚════════════════════════════════════════════════════════════════════════════════╝",
        "Stato Sonde Azzerato:",
        "  • Tool falliti in questa sessione (KO): 0",
        "  • Rimpalli / Troppi turni rilevati:     0",
        "  • Turni del compito in corso:           0",
        "",
        clearedFiles.length > 0
          ? `File di log azzerati su disco (${clearedFiles.length}):\n` + clearedFiles.map((x) => `  • ${x}`).join("\n")
          : "Nessun file di log pregresso da azzerare su disco.",
        "════════════════════════════════════════════════════════════════════════════════"
      ].join("\n");

      ctx.ui?.notify?.(resetSummary, "info");
      return;
    }

    const summary = [
      "╔════════════════════════════════════════════════════════════════════════════════╗",
      "║            📊 LITTLE-CODER — CRUSCOTTO SONDE DI OSSERVABILITÀ                 ║",
      "╚════════════════════════════════════════════════════════════════════════════════╝",
      `Stato Sessione Attiva:`,
      `  • Tool falliti in questa sessione (KO): ${totalToolFailuresInSession}`,
      `  • Rimpalli / Troppi turni rilevati:     ${totalExcessiveTurnEvents}`,
      `  • Turni del compito in corso:           ${turnNumber} (Soglia Allerta: ${threshold})`,
      "",
      `File di Log Persistiti su Disco:`,
      `  • Tool KO (JSONL):    ${paths.toolFailuresJsonl}`,
      `  • Tool KO (Leggibile): ${paths.toolFailuresReadable}`,
      `  • Troppi Turni (JSONL): ${paths.excessiveTurnsJsonl}`,
      `  • Troppi Turni (Leggibile): ${paths.excessiveTurnsReadable}`,
      "",
      lastFailure
        ? [
            `Ultimo Tool Fallito:`,
            `  • Tool:        ${lastFailure.tool_name}`,
            `  • Categoria:   ${lastFailure.error_category}`,
            `  • Diagnosi:    ${lastFailure.error_message.slice(0, 150)}...`,
            `  • Suggerimento: ${lastFailure.skill_improvement_recommendation}`,
          ].join("\n")
        : "Nessun errore di tool riscontrato di recente nella sessione corrente.",
      "",
      "Suggerimento: usa '/probe reset' oppure '/probe-reset' per azzerare contatori e log.",
      "════════════════════════════════════════════════════════════════════════════════"
    ].join("\n");

    ctx.ui?.notify?.(summary, "info");
  };

  pi.registerCommand("probe", {
    description: "Visualizza lo stato delle sonde di osservabilità (Tool KO e Troppi Turni). Usa '/probe reset' per azzerare.",
    handler: probeHandler
  });

  pi.registerCommand("diagnostics", {
    description: "Alias di /probe per report diagnostico delle sonde",
    handler: probeHandler
  });

  pi.registerCommand("probe-reset", {
    description: "Azzera lo stato e svuota i file di log delle sonde di osservabilità",
    handler: (args, ctx) => probeHandler("reset", ctx)
  });
}
