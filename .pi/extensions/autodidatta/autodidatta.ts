import { fileURLToPath } from "node:url";
/**
 * ============================================================================
 * RUOLO AUTODIDATTA: CONTEXT MASTER & META-APPRENDIMENTO PER LITTLE-CODER
 * ============================================================================
 * 
 * MOTIVAZIONE ARCHITETTURALE E PIPELINE:
 * L'Autodidatta entra in azione al termine di qualsiasi task dopo il completamento
 * o l'approvazione finale del Critic ("tutto a posto / lavoro completato" / "VERDICT: APPROVATO").
 * Opera in modalità post-task asincrona/batch.
 * 
 * Canali di Input (Sonde di Monitoraggio):
 *   1. Tool KO Log (tool_ko.log / logs/tool_failures.jsonl o tool_failures.log generati da observability-probe)
 *   2. Cycle / Loop Log (cycle_loops.log / logs/excessive_turns.jsonl o excessive_turns.log)
 * 
 * Pipeline Operativa in 3 Fasi:
 *   - FASE A: Analisi errori tool e aggiornamento di 'Skill Master' (skills/LITTLE_CODER_MASTER_SKILLS.md o skill_master.md)
 *             con schede operative, parametri corretti ed esempi few-shot.
 *   - FASE B: Analisi cicli eccessivi e aggiornamento di 'LLM Guide' (llm_guide.md o linee guida di progetto)
 *             con chiarimenti architetturali/dominio del repository.
 *   - FASE C: Sbianchettamento e reset completo dei file di log delle sonde
 *             (tool_ko.log e cycle_loops.log / tool_failures e excessive_turns) per evitare riprocessamenti ridondanti.
 * ============================================================================
 */

// Importazione moduli fs per persistenza, verifica esistenza e scansione directory
import { existsSync, mkdirSync, readFileSync, writeFileSync, appendFileSync, statSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { homedir } from "node:os";

export interface ToolKoEntry {
  timestamp: string;
  tool_name: string;
  arguments?: Record<string, unknown>;
  error_message: string;
  error_category: string;
  skill_improvement_recommendation?: string;
  source_file: string;
}

export interface CycleLoopEntry {
  timestamp: string;
  user_task: string;
  total_turns: number;
  threshold: number;
  trigger_reason: string;
  stuck_point_diagnosis: string;
  skills_help_recommendation?: string;
  ko_packet?: {
    verdict?: string;
    failed_check?: string;
    location?: string;
    root_cause?: string;
    exact_remediation?: string;
    do_not_touch?: string;
  };
  source_file: string;
}

export interface AutodidattaOptions {
  cwd?: string;
  skillMasterPath?: string;
  llmGuidePath?: string;
  toolKoLogs?: string[];
  cycleLoopLogs?: string[];
  forceClear?: boolean;
}

export interface AutodidattaRunResult {
  toolFailuresProcessed: number;
  excessiveCyclesProcessed: number;
  skillMasterUpdated: boolean;
  skillMasterPath: string;
  operationalCardsAdded: number;
  llmGuideUpdated: boolean;
  llmGuidePath: string;
  guideEntriesAdded: number;
  logsCleared: string[];
  autodidattaLogPath: string;
  summary: string;
}

// ---------------------------------------------------------------------------
// Risoluzione percorsi delle sonde di monitoraggio
// ---------------------------------------------------------------------------

export function resolveProbeLogs(cwd: string = process.cwd()): {
  toolKoLogs: string[];
  cycleLoopLogs: string[];
} {
  const toolKoCandidates: string[] = [
    join(cwd, "tool_ko.log"),
    join(cwd, "logs", "tool_ko.log"),
    join(cwd, "logs", "tool_failures.jsonl"),
    join(cwd, "logs", "tool_failures.log"),
    join(homedir(), ".config", "little-coder", "logs", "tool_failures.jsonl"),
    join(homedir(), ".config", "little-coder", "logs", "tool_failures.log"),
    join(homedir(), ".config", "little-coder", "logs", "tool_ko.log")
  ];

  if (process.env.LITTLE_CODER_TOOL_KO_LOG) {
    toolKoCandidates.unshift(process.env.LITTLE_CODER_TOOL_KO_LOG);
  }
  if (process.env.LITTLE_CODER_TOOL_FAILURES_LOG) {
    toolKoCandidates.unshift(process.env.LITTLE_CODER_TOOL_FAILURES_LOG);
  }

  const cycleLoopCandidates: string[] = [
    join(cwd, "cycle_loops.log"),
    join(cwd, "logs", "cycle_loops.log"),
    join(cwd, "logs", "excessive_turns.jsonl"),
    join(cwd, "logs", "excessive_turns.log"),
    join(homedir(), ".config", "little-coder", "logs", "excessive_turns.jsonl"),
    join(homedir(), ".config", "little-coder", "logs", "excessive_turns.log"),
    join(homedir(), ".config", "little-coder", "logs", "cycle_loops.log")
  ];

  if (process.env.LITTLE_CODER_CYCLE_LOOPS_LOG) {
    cycleLoopCandidates.unshift(process.env.LITTLE_CODER_CYCLE_LOOPS_LOG);
  }
  if (process.env.LITTLE_CODER_EXCESSIVE_TURNS_LOG) {
    cycleLoopCandidates.unshift(process.env.LITTLE_CODER_EXCESSIVE_TURNS_LOG);
  }

  return {
    toolKoLogs: Array.from(new Set(toolKoCandidates)),
    cycleLoopLogs: Array.from(new Set(cycleLoopCandidates))
  };
}

// ---------------------------------------------------------------------------
// Risoluzione percorsi file target: Skill Master e LLM Guide
// ---------------------------------------------------------------------------

export function resolveSkillMasterPath(_cwd: string = process.cwd()): string {
  // Il master_skill.md è UNICO per tutti i progetti e risiede nella cartella di Little-Coder:
  // non viene mai creato nei singoli workspace di progetto.
  if (process.env.LITTLE_CODER_MASTER_SKILLS_FILE) {
    return process.env.LITTLE_CODER_MASTER_SKILLS_FILE;
  }
  const here = dirname(fileURLToPath(import.meta.url));
  const globalSkillsMaster = join(here, "..", "..", "..", "skills", "master_skill.md");
  const globalRootMaster = join(here, "..", "..", "..", "master_skill.md");
  if (existsSync(globalSkillsMaster)) return globalSkillsMaster;
  if (existsSync(globalRootMaster)) return globalRootMaster;
  return globalSkillsMaster;
}

/**
 * Risoluzione intelligente del percorso del file di LLM Guide / Linee Guida.
 * 
 * MOTIVAZIONE ARCHITETTURALE E DI BUSINESS:
 * L'Autodidatta deve prioritariamente verificare se nel workspace esiste già un file di guida attivo
 * (es. 'llm_guide.md', 'PROJECT_GUIDE_LLM.md', 'PROJECT_GUIDELINES.md', 'GUIDELINES.md' o simili con pattern *guide*.md)
 * per evitare di generare file duplicati o ridondanti quando è già presente
 * un documento ufficiale di progetto preso in considerazione all'avvio dell'applicazione.
 */
export function resolveLlmGuidePath(cwd: string = process.cwd()): string {
  // 1. Variabili d'ambiente esplicite configurate all'avvio
  if (process.env.LITTLE_CODER_LLM_GUIDE_FILE && existsSync(process.env.LITTLE_CODER_LLM_GUIDE_FILE)) {
    return process.env.LITTLE_CODER_LLM_GUIDE_FILE;
  }
  if (process.env.LITTLE_CODER_GUIDELINES_FILE && existsSync(process.env.LITTLE_CODER_GUIDELINES_FILE)) {
    return process.env.LITTLE_CODER_GUIDELINES_FILE;
  }

  // 2. File candidati prioritari noti
  const knownCandidates = [
    join(cwd, "llm_guide.md"),
    join(cwd, "skills", "llm_guide.md"),
    join(cwd, "PROJECT_GUIDE_LLM.md"),
    join(cwd, "PROJECT_GUIDELINES.md"),
    join(cwd, "GUIDELINES.md"),
    join(cwd, "PROJECT_GUIDE.md"),
    join(cwd, "project_guide.md"),
    join(cwd, "LLM_GUIDE.md"),
    join(cwd, "skills", "PROJECT_GUIDELINES.md")
  ];

  for (const c of knownCandidates) {
    if (existsSync(c)) return c;
  }

  // 3. Scansione euristica: verifica se nel workspace esiste già un file .md simile di linee guida
  try {
    if (existsSync(cwd)) {
      const files = readdirSync(cwd);
      const isGuideCandidate = (filename: string) => {
        const lower = filename.toLowerCase();
        if (!lower.endsWith(".md")) return false;
        if (lower === "readme.md" || lower === "changelog.md" || lower === "license.md" || lower === "notice.md" || lower === "agents.md") {
          return false;
        }
        return lower.includes("guide") || lower.includes("guideline") || lower.includes("llm");
      };

      const matched = files.find(isGuideCandidate);
      if (matched) {
        return join(cwd, matched);
      }
    }
  } catch {
    // Gestione resiliente in caso di permessi limitati sulla cartella
  }

  // 4. Fallback predefinito se nessun file simile esiste nel workspace
  return join(cwd, "PROJECT_GUIDELINES.md");
}

// ---------------------------------------------------------------------------
// Risoluzione e scrittura persistente log dell'Autodidatta (logs/autodidatta.log)
// ---------------------------------------------------------------------------

export function resolveAutodidattaLogPath(cwd: string = process.cwd()): string {
  if (process.env.LITTLE_CODER_AUTODIDATTA_LOG) {
    return process.env.LITTLE_CODER_AUTODIDATTA_LOG;
  }
  const primary = join(cwd, "logs", "autodidatta.log");
  try {
    const parent = dirname(primary);
    if (!existsSync(parent)) {
      mkdirSync(parent, { recursive: true });
    }
    return primary;
  } catch {
    const fallbackDir = join(homedir(), ".config", "little-coder", "logs");
    try {
      if (!existsSync(fallbackDir)) mkdirSync(fallbackDir, { recursive: true });
      return join(fallbackDir, "autodidatta.log");
    } catch {
      return join(cwd, "autodidatta.log");
    }
  }
}

export function writeAutodidattaLog(cwd: string, text: string): string {
  try {
    const logPath = resolveAutodidattaLogPath(cwd);
    const parent = dirname(logPath);
    if (!existsSync(parent)) {
      mkdirSync(parent, { recursive: true });
    }
    appendFileSync(logPath, text + "\n", "utf-8");
    return logPath;
  } catch {
    return "";
  }
}

// ---------------------------------------------------------------------------
// Parsing canali di input: Tool KO Logs
// ---------------------------------------------------------------------------

export function parseToolKoFile(filePath: string): ToolKoEntry[] {
  if (!existsSync(filePath)) return [];
  let content = "";
  try {
    content = readFileSync(filePath, "utf-8").trim();
  } catch {
    return [];
  }
  if (!content) return [];

  const entries: ToolKoEntry[] = [];

  // 1. Prova parsing linea per linea come JSONL
  const lines = content.split("\n");
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
      try {
        const obj = JSON.parse(trimmed);
        if (obj && (obj.tool_name || obj.toolName)) {
          entries.push({
            timestamp: obj.timestamp || new Date().toISOString(),
            tool_name: String(obj.tool_name || obj.toolName || "unknown"),
            arguments: obj.arguments || obj.args || {},
            error_message: String(obj.error_message || obj.errorText || obj.errorMessage || "Unknown tool error"),
            error_category: String(obj.error_category || obj.category || "GENERIC_TOOL_ERROR"),
            skill_improvement_recommendation: obj.skill_improvement_recommendation || obj.recommendation || "",
            source_file: filePath
          });
          continue;
        }
      } catch {
        // Se la riga non è JSON valido, passa al fallback testuale
      }
    }
  }

  if (entries.length > 0) {
    return entries;
  }

  // 2. Parsing formato log leggibile testuale (blocchi delimitati da 🔴 [TOOL KO DETECTED])
  const blocks = content.split(/🔴\s*\[TOOL KO DETECTED\]/i);
  for (const blk of blocks) {
    const bTrimmed = blk.trim();
    if (!bTrimmed) continue;

    const toolMatch = bTrimmed.match(/Tool\s*(?:Invocato)?:?\s*([a-zA-Z0-9_-]+)/i);
    const catMatch = bTrimmed.match(/Categoria:?\s*([a-zA-Z0-9_]+)/i);
    const errMatch = bTrimmed.match(/Errore:?\s*([^\n]+)/i);
    const recMatch = bTrimmed.match(/Suggerimento(?:\s*Miglioramento\s*Skill)?:?\s*([^\n]+)/i);

    if (toolMatch) {
      entries.push({
        timestamp: new Date().toISOString(),
        tool_name: toolMatch[1].trim(),
        arguments: {},
        error_message: errMatch ? errMatch[1].trim() : "Tool failure detected in log block",
        error_category: catMatch ? catMatch[1].trim() : "GENERIC_TOOL_ERROR",
        skill_improvement_recommendation: recMatch ? recMatch[1].trim() : "",
        source_file: filePath
      });
    }
  }

  return entries;
}

// ---------------------------------------------------------------------------
// Parsing canali di input: Cycle / Loop Logs
// ---------------------------------------------------------------------------

export function parseCycleLoopsFile(filePath: string): CycleLoopEntry[] {
  if (!existsSync(filePath)) return [];
  let content = "";
  try {
    content = readFileSync(filePath, "utf-8").trim();
  } catch {
    return [];
  }
  if (!content) return [];

  const entries: CycleLoopEntry[] = [];

  // 1. Prova parsing JSONL
  const lines = content.split("\n");
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
      try {
        const obj = JSON.parse(trimmed);
        if (obj && (obj.total_turns !== undefined || obj.trigger_reason || obj.stuck_point_diagnosis)) {
          entries.push({
            timestamp: obj.timestamp || new Date().toISOString(),
            user_task: String(obj.user_task || obj.userTask || "Unspecified task"),
            total_turns: Number(obj.total_turns || obj.totalTurns || 0),
            threshold: Number(obj.threshold || 5),
            trigger_reason: String(obj.trigger_reason || obj.triggerReason || "EXCESSIVE_TURNS"),
            stuck_point_diagnosis: String(obj.stuck_point_diagnosis || obj.stuckPointDiagnosis || "Possibile loop o stallo"),
            skills_help_recommendation: obj.skills_help_recommendation || obj.skillsHelpRecommendation || "",
            ko_packet: obj.ko_packet || undefined,
            source_file: filePath
          });
          continue;
        }
      } catch {
        // Fallback testuale
      }
    }
  }

  if (entries.length > 0) {
    return entries;
  }

  // 2. Parsing formato log leggibile testuale (blocchi ⚠️ [TROPPI TURNI / RIMPALLO RILEVATO])
  const blocks = content.split(/⚠️\s*\[TROPPI TURNI \/ RIMPALLO RILEVATO\]/i);
  for (const blk of blocks) {
    const bTrimmed = blk.trim();
    if (!bTrimmed) continue;

    const taskMatch = bTrimmed.match(/Task Utente:?\s*([^\n]+)/i);
    const turnsMatch = bTrimmed.match(/Turni Effettuati:?\s*(\d+)/i);
    const triggerMatch = bTrimmed.match(/Motivo Trigger:?\s*([^\n]+)/i);
    const diagMatch = bTrimmed.match(/DIAGNOSI PUNTO DI INCASTRO:?\s*([^\n]+)/i);
    const recMatch = bTrimmed.match(/RACCOMANDAZIONE(?:\s*SKILLS)?:?\s*([^\n]+)/i);

    if (turnsMatch || diagMatch || triggerMatch) {
      entries.push({
        timestamp: new Date().toISOString(),
        user_task: taskMatch ? taskMatch[1].trim() : "Unspecified task",
        total_turns: turnsMatch ? parseInt(turnsMatch[1], 10) : 0,
        threshold: 5,
        trigger_reason: triggerMatch ? triggerMatch[1].trim() : "EXCESSIVE_TURNS_OR_LOOP",
        stuck_point_diagnosis: diagMatch ? diagMatch[1].trim() : "Rimpallo o loop iterativo rilevato",
        skills_help_recommendation: recMatch ? recMatch[1].trim() : "",
        source_file: filePath
      });
    }
  }

  return entries;
}

// ---------------------------------------------------------------------------
// FASE A: Generazione Schede Operative Few-Shot per Skill Master
// ---------------------------------------------------------------------------

export function generateOperationalCard(entry: ToolKoEntry): string {
  const toolName = entry.tool_name.toLowerCase();
  const category = entry.error_category;

  let ruleAndParams = "";
  let correctExample = "";
  let antiPattern = "";

  switch (category) {
    case "WRITE_ON_EXISTING_FILE":
      ruleAndParams = "- **Regola Tassativa**: `write` fallisce SEMPRE se il file esiste già su disco.\n" +
        "- **Parametri Corretti `edit`**: usare sempre `edit` con `path`, `oldText` (10-30 righe contestualizzate) e `newText`.";
      correctExample = JSON.stringify(
        {
          name: "edit",
          input: {
            path: "/path/to/existing_file.ts",
            oldText: "  // riga originale da sostituire con contesto\n  const x = 1;",
            newText: "  // riga modificata con fix applicato\n  const x = 2;"
          }
        },
        null,
        2
      );
      antiPattern = JSON.stringify(
        {
          name: "write",
          input: {
            path: "/path/to/existing_file.ts",
            content: "intero file riscritto..."
          }
        },
        null,
        2
      );
      break;

    case "EDIT_STRING_NOT_FOUND":
      ruleAndParams = "- **Regola Tassativa**: Se la stringa in `oldText` non viene trovata, NON ripetere la chiamata identica!\n" +
        "- **Procedura Obbligatoria**: eseguire subito un `read` mirato con `offset` e `limit` sulle sole 10-15 righe coinvolte per verificare spazi e fine riga reali CRLF, poi rieseguire `edit` a riga intera.";
      correctExample = "// Step 1: read mirato\n" +
        JSON.stringify({ name: "read", input: { path: "/path/to/file.ts", offset: 40, limit: 15 } }, null, 2) +
        "\n// Step 2: edit a riga intera con testo verificato\n" +
        JSON.stringify({ name: "edit", input: { path: "/path/to/file.ts", oldText: "  function test() {\n    return false;\n  }", newText: "  function test() {\n    return true;\n  }" } }, null, 2);
      antiPattern = "// Anti-Pattern: retry identico o tentativi alla cieca\n" +
        JSON.stringify({ name: "edit", input: { path: "/path/to/file.ts", oldText: "return false;", newText: "return true;" } }, null, 2);
      break;

    case "EDIT_NOOP_IDENTICAL_CONTENT":
      ruleAndParams = "- **Regola Tassativa**: `oldText` e `newText` DEVONO essere rigorosamente diversi (`oldText !== newText`). Le chiamate identiche vengono respinte all'istante dal runtime.";
      correctExample = JSON.stringify(
        {
          name: "edit",
          input: {
            path: "/path/to/file.ts",
            oldText: "  const status = 'PENDING';",
            newText: "  const status = 'CONFIRMED';"
          }
        },
        null,
        2
      );
      antiPattern = JSON.stringify(
        {
          name: "edit",
          input: {
            path: "/path/to/file.ts",
            oldText: "  const status = 'PENDING';",
            newText: "  const status = 'PENDING';"
          }
        },
        null,
        2
      );
      break;

    case "UNQUOTED_PATH_WITH_SPACES":
      ruleAndParams = "- **Regola Tassativa**: In Little-Coder la directory di lavoro (CWD) è già posizionata nella root del progetto. È inutile e vietato fare 'cd' preventivo.\n" +
        "- Se si specifica un percorso con spazi, racchiuderlo SEMPRE tra doppi apici (\"...\").";
      correctExample = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "./mvnw test-compile -q"
          }
        },
        null,
        2
      );
      antiPattern = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "cd /path/con spazi/progetto && ./mvnw test"
          }
        },
        null,
        2
      );
      break;

    case "SCRIPT_PATCHING_FORBIDDEN":
      ruleAndParams = "- **Stone Rule Tassativa**: VIETATO modificare codice sorgente o file di progetto usando script Python/Node/bash o replace ausiliari.\n" +
        "- Usare ESCLUSIVAMENTE il tool nativo 'edit' per modifiche chirurgiche (10-30 righe per blocco).";
      correctExample = JSON.stringify(
        {
          name: "edit",
          input: {
            path: "src/main/java/org/example/Service.java",
            edits: [
              {
                oldText: "    public void doAction() {\n        legacyCode();\n    }",
                newText: "    public void doAction() {\n        updatedCode();\n    }"
              }
            ]
          }
        },
        null,
        2
      );
      antiPattern = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "python3 /tmp/fix_service.py"
          }
        },
        null,
        2
      );
      break;

    case "WINDOWS_PYTHON3_NOT_FOUND":
      ruleAndParams = "- **Regola Tassativa**: Su host Windows l'interprete registrato a sistema è `python` (eseguire `python3` restituisce exit code 127: command not found).\n" +
        "- Racchiudere sempre i percorsi contenenti spazi tra doppi apici (`\"...\"`).";
      correctExample = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "python script.py --arg value"
          }
        },
        null,
        2
      );
      antiPattern = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "python3 script.py"
          }
        },
        null,
        2
      );
      break;

    case "SHELL_REDIRECTION_BLOCKED":
      ruleAndParams = "- **Regola Tassativa**: La shell whitelist blocca categoricamente redirect su file (`>`, `>>`, `cat << EOF > file`).\n" +
        "- Usare ESCLUSIVAMENTE `write` per creare file nuovi ed `edit` per modificare file esistenti.";
      correctExample = JSON.stringify(
        {
          name: "write",
          input: {
            path: "/path/to/new_file.sql",
            content: "INSERT INTO schema.tabella VALUES (1, 'TEST');"
          }
        },
        null,
        2
      );
      antiPattern = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "echo 'INSERT INTO ...' > schema.sql"
          }
        },
        null,
        2
      );
      break;

    case "SHELL_INLINE_INTERPRETER_BLOCKED":
      ruleAndParams = "- **Regola Tassativa**: Vietato eseguire codice arbitrario inline con `node -e \"...\"` o `python -c \"...\"`.\n" +
        "- Scrivere prima lo script su file fisico con `write`, eseguirlo con `bash` (`node script.mjs`) e ripulirlo al termine con `rm`.";
      correctExample = "// Step 1: write script.mjs\n" +
        JSON.stringify({ name: "write", input: { path: "check.mjs", content: "console.log('OK');" } }, null, 2) +
        "\n// Step 2: bash execution\n" +
        JSON.stringify({ name: "bash", input: { command: "node check.mjs && rm check.mjs" } }, null, 2);
      antiPattern = JSON.stringify(
        {
          name: "bash",
          input: {
            command: "node -e \"console.log('OK');\""
          }
        },
        null,
        2
      );
      break;

    default:
      ruleAndParams = `- **Regola Operativa**: Consultare le linee guida del tool '${toolName}'. Errore riscontrato: ${entry.error_message}.\n` +
        `- **Suggerimento**: ${entry.skill_improvement_recommendation || "Rispettare le convenzioni di schema e parametri formali del tool."}`;
      correctExample = JSON.stringify(
        {
          name: toolName,
          input: entry.arguments && Object.keys(entry.arguments).length > 0 ? entry.arguments : { path: "/verified/path" }
        },
        null,
        2
      );
      antiPattern = `// Errore: ${entry.error_message}`;
      break;
  }

  return [
    `#### 🛠️ Scheda Operativa Autodidatta: \`${entry.tool_name}\` — [${category}]`,
    `> **Data Apprendimento**: ${entry.timestamp}`,
    `> **Diagnosi Errore**: ${entry.error_message.slice(0, 200)}`,
    "",
    "##### Regole e Parametri Corretti:",
    ruleAndParams,
    "",
    "##### Esempio Few-Shot Corretto:",
    "```json",
    correctExample,
    "```",
    "",
    "##### Anti-Pattern da Evitare:",
    "```json",
    antiPattern,
    "```",
    ""
  ].join("\n");
}

// ---------------------------------------------------------------------------
// FASE B: Generazione Chiarimenti Architetturali / Dominio per LLM Guide
// ---------------------------------------------------------------------------

/**
 * Limita la lunghezza massima del documento a un budget rigoroso (default 120 righe)
 * per prevenire il sovraccarico cognitivo del modello MoE (Ornith 1.5 35B-A3B).
 */
export function compactDocumentLines(content: string, maxLines: number = 120): string {
  const lines = content.split("\n");
  if (lines.length <= maxLines) return content;
  const header = lines.slice(0, 20);
  const tail = lines.slice(lines.length - (maxLines - 25));
  return [
    ...header,
    "",
    "> [!NOTE] Compattazione automatica Autodidatta applicata per preservare il budget di 120 righe per modello MoE.",
    "",
    ...tail
  ].join("\n");
}

export function generateLlmGuideClarification(entry: CycleLoopEntry): string {
  const trigger = entry.trigger_reason || "LOOP_OR_EXCESSIVE_TURNS";
  const koLines: string[] = [];
  if (entry.ko_packet) {
    if (entry.ko_packet.failed_check) koLines.push(`* **Failed Check**: ${entry.ko_packet.failed_check}`);
    if (entry.ko_packet.location) koLines.push(`* **Location**: ${entry.ko_packet.location}`);
    if (entry.ko_packet.root_cause) koLines.push(`* **Root Cause**: ${entry.ko_packet.root_cause}`);
    if (entry.ko_packet.exact_remediation) koLines.push(`* **Exact Remediation**: ${entry.ko_packet.exact_remediation}`);
    if (entry.ko_packet.do_not_touch) koLines.push(`* **Do Not Touch**: ${entry.ko_packet.do_not_touch}`);
  }

  return [
    `### 🔄 Chiarimento Architetturale & Risoluzione Stallo: [${trigger}]`,
    `> **Data Diagnosi**: ${entry.timestamp}`,
    `> **Turni Rilevati**: ${entry.total_turns} (Soglia Allerta: ${entry.threshold})`,
    `> **Contesto Task**: ${entry.user_task}`,
    "",
    "#### 🔍 Diagnosi del Punto di Incastro:",
    `* ${entry.stuck_point_diagnosis}`,
    "",
    "#### 💡 Regole di Dominio e Azioni Correttive:",
    ...(koLines.length > 0 ? koLines : [
      `* ${entry.skills_help_recommendation || "Adottare il protocollo di recupero anti-loop: stop ai retry identici e verifica preliminare con read mirato."}`
    ]),
    "* **Stop all'Over-Deliberation**: limitare la consultazione preventiva a max 2-3 file target; implementare subito e verificare con test dedicati.",
    "* **Stopping Condition Immediata**: non appena il verdetto del Critic è `APPROVATO` o `GREEN_LIGHT` e i test hanno esito positivo, terminare il turno senza avviare nuove deliberazioni ridondanti.",
    ""
  ].join("\n");
}

// ---------------------------------------------------------------------------
// FASE C: Sbianchettamento e Reset dei File di Log delle Sonde
// ---------------------------------------------------------------------------

export function resetProbeLogs(cwd: string = process.cwd(), customLogs?: string[]): string[] {
  const probePaths = resolveProbeLogs(cwd);
  const candidates = customLogs || [...probePaths.toolKoLogs, ...probePaths.cycleLoopLogs];
  const cleared: string[] = [];

  for (const filePath of candidates) {
    try {
      if (existsSync(filePath)) {
        const content = readFileSync(filePath, "utf-8");
        if (content.trim().length > 0) {
          // Archiviazione storica preventiva prima dello sbianchettamento
          const historyPath = filePath.replace(/(\.[a-zA-Z0-9]+)$/, ".history$1");
          appendFileSync(historyPath, content.endsWith("\n") ? content : content + "\n", "utf-8");
        }
        writeFileSync(filePath, "", "utf-8");
        cleared.push(filePath);
      }
    } catch {
      // Ignora errori di permesso o file lockati
    }
  }

  return cleared;
}

// ---------------------------------------------------------------------------
// Pipeline Completa Autodidatta (Fase A -> Fase B -> Fase C)
// ---------------------------------------------------------------------------

export function runAutodidattaPipeline(options: AutodidattaOptions = {}): AutodidattaRunResult {
  const cwd = options.cwd || process.cwd();
  const probePaths = resolveProbeLogs(cwd);

  const toolLogs = options.toolKoLogs || probePaths.toolKoLogs;
  const cycleLogs = options.cycleLoopLogs || probePaths.cycleLoopLogs;

  const skillMasterTarget = options.skillMasterPath || resolveSkillMasterPath(cwd);
  const llmGuideTarget = options.llmGuidePath || resolveLlmGuidePath(cwd);

  // 1. Estrazione e deduplicazione errori tool
  const allToolErrors: ToolKoEntry[] = [];
  for (const f of toolLogs) {
    const list = parseToolKoFile(f);
    allToolErrors.push(...list);
  }

  const uniqueToolErrors = new Map<string, ToolKoEntry>();
  for (const err of allToolErrors) {
    const key = `${err.tool_name}::${err.error_category}`;
    if (!uniqueToolErrors.has(key)) {
      uniqueToolErrors.set(key, err);
    }
  }

  // 2. Estrazione e deduplicazione cicli eccessivi / loop
  const allCycleLoops: CycleLoopEntry[] = [];
  for (const f of cycleLogs) {
    const list = parseCycleLoopsFile(f);
    allCycleLoops.push(...list);
  }

  const uniqueCycleLoops = new Map<string, CycleLoopEntry>();
  for (const loop of allCycleLoops) {
    const key = `${loop.trigger_reason}::${loop.stuck_point_diagnosis.slice(0, 50)}`;
    if (!uniqueCycleLoops.has(key)) {
      uniqueCycleLoops.set(key, loop);
    }
  }

  // -------------------------------------------------------------------------
  // FASE A: Aggiornamento Skill Master con nuove schede operative
  // -------------------------------------------------------------------------
  let skillMasterUpdated = false;
  let operationalCardsAdded = 0;

  if (uniqueToolErrors.size > 0) {
    let existingContent = "";
    if (existsSync(skillMasterTarget)) {
      try {
        existingContent = readFileSync(skillMasterTarget, "utf-8");
      } catch {
        existingContent = "";
      }
    }

    const cardsToAppend: string[] = [];
    for (const [_, entry] of uniqueToolErrors) {
      const cardSignature = `#### 🛠️ Scheda Operativa Autodidatta: \`${entry.tool_name}\` — [${entry.error_category}]`;
      if (!existingContent.includes(cardSignature)) {
        cardsToAppend.push(generateOperationalCard(entry));
        operationalCardsAdded++;
      }
    }

    if (cardsToAppend.length > 0) {
      const parentDir = dirname(skillMasterTarget);
      if (!existsSync(parentDir)) {
        mkdirSync(parentDir, { recursive: true });
      }

      const sectionHeader = "\n\n## 19. Registro Meta-Apprendimento Autodidatta (Continuous Tool Learning)\n" +
        "> Sezione auto-generata e mantenuta dal ruolo Autodidatta. Raccoglie schede operative few-shot aggiornate a partire dagli errori registrati dalle sonde di osservabilità.\n\n";

      let newContent = existingContent;
      if (!newContent.includes("## 19. Registro Meta-Apprendimento Autodidatta")) {
        newContent += sectionHeader;
      }
      newContent += cardsToAppend.join("\n") + "\n";
      // Mantiene sempre il contenuto preesistente di master_skill.md scrivendo in append in coda (nessun troncamento a 120 righe).

      try {
        writeFileSync(skillMasterTarget, newContent, "utf-8");
        skillMasterUpdated = true;
      } catch {
        skillMasterUpdated = false;
      }
    }
  }

  // -------------------------------------------------------------------------
  // FASE B: Aggiornamento LLM Guide con chiarimenti architetturali
  // MOTIVAZIONE ARCHITETTURALE E DI IDEMPOTENZA:
  // L'Autodidatta verifica se esiste già un file di guida (es. PROJECT_GUIDE_LLM.md o
  // PROJECT_GUIDELINES.md). Se presente, preserva integralmente il contenuto preesistente
  // e accoda le correzioni sotto la sezione di diagnosi solo se non sono già presenti,
  // evitando duplicazioni ricorsive ad ogni ciclo.
  // -------------------------------------------------------------------------
  let llmGuideUpdated = false;
  let guideEntriesAdded = 0;

  if (uniqueCycleLoops.size > 0) {
    let existingGuide = "";
    if (existsSync(llmGuideTarget)) {
      try {
        existingGuide = readFileSync(llmGuideTarget, "utf-8");
      } catch {
        existingGuide = "";
      }
    } else {
      existingGuide = "# 🧭 LITTLE CODER — LLM GUIDE & DOMAIN CLARIFICATIONS\n" +
        "> Guida architetturale e chiarimenti di dominio generati e mantenuti dall'agente Autodidatta.\n\n";
    }

    const clarificationsToAppend: string[] = [];
    for (const [_, loopEntry] of uniqueCycleLoops) {
      const trigger = loopEntry.trigger_reason || "LOOP_OR_EXCESSIVE_TURNS";
      const diagnosisSnippet = (loopEntry.stuck_point_diagnosis || "").trim();
      const taskSnippet = (loopEntry.user_task || "").slice(0, 60).trim();

      // Funzione di verifica presenza per garantire idempotenza assoluta
      const isAlreadyPresent = (text: string) => {
        const exactSig = `### 🔄 Chiarimento Architetturale & Risoluzione Stallo: [${trigger}]`;
        if (text.includes(exactSig)) return true;

        // Se la diagnosi del punto di incastro è già presente nel testo
        if (diagnosisSnippet && diagnosisSnippet.length > 20 && text.includes(diagnosisSnippet)) {
          return true;
        }

        // Se il task utente e parte significativa della diagnosi sono già presenti
        if (taskSnippet && taskSnippet.length > 20 && text.includes(taskSnippet) && diagnosisSnippet && text.includes(diagnosisSnippet.slice(0, 30))) {
          return true;
        }

        return false;
      };

      const pendingText = clarificationsToAppend.join("\n");
      if (!isAlreadyPresent(existingGuide) && !isAlreadyPresent(pendingText)) {
        clarificationsToAppend.push(generateLlmGuideClarification(loopEntry));
        guideEntriesAdded++;
      }
    }

    if (clarificationsToAppend.length > 0) {
      const parentDir = dirname(llmGuideTarget);
      if (!existsSync(parentDir)) {
        mkdirSync(parentDir, { recursive: true });
      }

      let newGuide = existingGuide;
      const hasAutodidattaSection = newGuide.includes("## 🔄 Diagnosi Rimpalli e Ottimizzazioni Architetturali Autodidatta") ||
        newGuide.includes("Diagnosi Rimpalli e Ottimizzazioni Architetturali Autodidatta");

      if (!hasAutodidattaSection) {
        newGuide += (newGuide.endsWith("\n\n") ? "" : newGuide.endsWith("\n") ? "\n" : "\n\n") +
          "## 🔄 Diagnosi Rimpalli e Ottimizzazioni Architetturali Autodidatta\n" +
          "> Chiarimenti e regole di dominio estratti dall'analisi dei loop e dei rimpalli turni.\n\n";
      } else if (!newGuide.endsWith("\n\n")) {
        newGuide += newGuide.endsWith("\n") ? "\n" : "\n\n";
      }

      newGuide += clarificationsToAppend.join("\n") + "\n";
      if (llmGuideTarget.endsWith("llm_guide.md")) {
        newGuide = compactDocumentLines(newGuide, 120);
      }

      try {
        writeFileSync(llmGuideTarget, newGuide, "utf-8");
        llmGuideUpdated = true;
      } catch {
        llmGuideUpdated = false;
      }
    }
  }

  // -------------------------------------------------------------------------
  // FASE C: Sbianchettamento e reset completo dei log delle sonde
  // -------------------------------------------------------------------------
  const logsToClear = [...toolLogs, ...cycleLogs];
  const logsCleared = resetProbeLogs(cwd, logsToClear);

  // -------------------------------------------------------------------------
  // REGISTRAZIONE PERSISTENTE DEI LOG DELL'AUTODIDATTA (logs/autodidatta.log)
  // -------------------------------------------------------------------------
  const autodidattaLogPath = resolveAutodidattaLogPath(cwd);
  const now = new Date().toISOString();
  const logEntries: string[] = [
    `================================================================================`,
    `🎓 [AUTODIDATTA META-LEARNING RUN] ${now}`,
    `--------------------------------------------------------------------------------`,
    `Workspace CWD: ${cwd}`,
    `Sonde Ispezionate:`,
    ...toolLogs.map(p => `  • Tool KO: ${p} (errori rilevati: ${parseToolKoFile(p).length})`),
    ...cycleLogs.map(p => `  • Cycle Loops: ${p} (loop rilevati: ${parseCycleLoopsFile(p).length})`),
    `Analisi Errori Tool: ${allToolErrors.length} totali (${uniqueToolErrors.size} pattern unici)`,
    `Analisi Rimpalli/Loop: ${allCycleLoops.length} totali (${uniqueCycleLoops.size} pattern unici)`,
    `Fase A - Skill Master: ${skillMasterUpdated ? `Aggiornato (+${operationalCardsAdded} schede operative) -> ${skillMasterTarget}` : "Nessuna nuova scheda necessaria"}`,
    `Fase B - LLM Guide:    ${llmGuideUpdated ? `Aggiornato (+${guideEntriesAdded} chiarimenti) -> ${llmGuideTarget}` : "Nessun nuovo chiarimento necessario"}`,
    `Fase C - Sbianchettamento Sonde: ${logsCleared.length} file resettati a 0 byte:`,
    ...(logsCleared.length > 0 ? logsCleared.map(p => `  • Sbianchettato: ${p}`) : ["  • Nessun file presente da sbianchettare"]),
    `================================================================================\n`
  ];
  writeAutodidattaLog(cwd, logEntries.join("\n"));

  const summary = [
    `🎓 Autodidatta Pipeline Completata:`,
    `  • Errori Tool processati: ${allToolErrors.length} (${operationalCardsAdded} nuove schede operative in Skill Master)`,
    `  • Cicli/Loop processati:  ${allCycleLoops.length} (${guideEntriesAdded} chiarimenti architetturali in LLM Guide)`,
    `  • Skill Master aggiornato: ${skillMasterUpdated ? `Sì (${skillMasterTarget})` : "Nessuna nuova scheda"}`,
    `  • LLM Guide aggiornata:   ${llmGuideUpdated ? `Sì (${llmGuideTarget})` : "Nessun nuovo chiarimento"}`,
    `  • Log sonde sbianchettati: ${logsCleared.length} file resettati a 0 byte`,
    `  • Log Autodidatta salvato: ${autodidattaLogPath}`
  ].join("\n");

  return {
    toolFailuresProcessed: allToolErrors.length,
    excessiveCyclesProcessed: allCycleLoops.length,
    skillMasterUpdated,
    skillMasterPath: skillMasterTarget,
    operationalCardsAdded,
    llmGuideUpdated,
    llmGuidePath: llmGuideTarget,
    guideEntriesAdded,
    logsCleared,
    autodidattaLogPath,
    summary
  };
}

// ---------------------------------------------------------------------------
// Verifica condizioni di attivazione Autodidatta al termine del task
// ---------------------------------------------------------------------------

export function shouldTriggerAutodidatta(messages: Array<{ role?: string; content?: unknown }>, cwd: string = process.cwd()): boolean {
  // 1. Verifica se ci sono file di log con contenuto da elaborare
  const probePaths = resolveProbeLogs(cwd);
  const allLogs = [...probePaths.toolKoLogs, ...probePaths.cycleLoopLogs];
  for (const f of allLogs) {
    try {
      if (existsSync(f) && statSync(f).size > 0) {
        return true;
      }
    } catch {
      // Ignora errori stat
    }
  }

  // 2. Verifica se l'ultimo messaggio o verdetto del Critic indica approvazione o completamento
  if (!messages || messages.length === 0) return false;
  const lastMsg = messages[messages.length - 1];
  const text = JSON.stringify(lastMsg.content || "").toLowerCase();

  const approvalKeywords = [
    "verdict: approvato",
    "verdict:approvato",
    "verdict: green_light",
    "verdict:green_light",
    "green_light",
    "tutto a posto",
    "lavoro completato",
    "task completato",
    "task done"
  ];

  return approvalKeywords.some(k => text.includes(k));
}
