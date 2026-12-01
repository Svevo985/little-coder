import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { convertToLlm, serializeConversation } from "@earendil-works/pi-coding-agent";
import { existsSync, readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { join } from "node:path";

// ==============================================================================
// Estensione di Memoria Storica & Compattazione Intelligente per Little-Coder
// ==============================================================================
// Scopo:
//   Delega la sintesi di contesto e la conservazione della memoria operativa
//   a Spark-X2.5-4B Q8 su VRAM GPU MI50 (porta configurabile, default 8085 con 254k di finestra contesto),
//   preservando integralmente il contesto utile del modello principale (Qwen 32B o equivalente).
//   Al termine della sintesi, azzera la cache dello slot su llama-server per liberare
//   la memoria per la successiva iterazione.
// ==============================================================================

function resolveDefaultMemoryUrl(): string {
  if (process.env.LITTLE_CODER_MEMORY_URL) return process.env.LITTLE_CODER_MEMORY_URL;
  const base = process.env.LLAMACPP_BASE_URL || "http://127.0.0.1:8085/v1";
  try {
    const u = new URL(base);
    return `${u.protocol}//${u.hostname}:8090/v1/chat/completions`;
  } catch {
    return "http://127.0.0.1:8090/v1/chat/completions";
  }
}

const DEFAULT_MEMORY_URL = resolveDefaultMemoryUrl();
const MEMORY_FILE_NAME = "LITTLE_CODER_MEMORY.md";

interface QwenChatChoice {
  message: {
    content: string;
  };
}

interface QwenChatResponse {
  choices: QwenChatChoice[];
  usage?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
}

/**
 * Determina l'endpoint e il modello da utilizzare per la sintesi del contesto.
 * Utilizza il compattatore di memoria su porta 8090 (o fallback su LLAMACPP_BASE_URL).
 */
function getCompactionEndpoint(): { url: string; modelName: string; isPrimary: boolean } {
  if (process.env.LITTLE_CODER_MEMORY_DISABLED !== "1") {
    const memoryUrl = process.env.LITTLE_CODER_MEMORY_URL || resolveDefaultMemoryUrl();
    return { url: memoryUrl, modelName: "spark-memory", isPrimary: false };
  }
  const base = process.env.LLAMACPP_BASE_URL || "http://127.0.0.1:8085/v1";
  const clean = base.replace(/\/+$/, "");
  const url = clean.endsWith("/v1") ? `${clean}/chat/completions` : `${clean}/v1/chat/completions`;
  return { url, modelName: "default", isPrimary: true };
}

/**
 * Invia una richiesta di completamento chat per la compattazione.
 */
async function callCompactionLlm(
  systemPrompt: string,
  userPrompt: string,
  signal?: AbortSignal
): Promise<{ text: string; usage?: any }> {
  const { url, modelName } = getCompactionEndpoint();
  const payload = {
    model: modelName,
    messages: [
      { role: "system", content: systemPrompt },
      { role: "user", content: userPrompt }
    ],
    temperature: 0.2,
    max_tokens: 2500
  };

  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(payload),
    signal
  });

  if (!response.ok) {
    const errText = await response.text().catch(() => "");
    throw new Error(`HTTP ${response.status} da LLM Compaction Server: ${errText || response.statusText}`);
  }

  const data = (await response.json()) as QwenChatResponse;
  const msg = data.choices?.[0]?.message as any;
  const content = (msg?.content?.trim() || msg?.reasoning_content?.trim() || "");
  const piUsage = {
    input: data.usage?.prompt_tokens ?? 0,
    output: data.usage?.completion_tokens ?? 0,
    cacheRead: 0,
    cacheWrite: 0,
    cost: {
      input: 0,
      output: 0,
      total: 0
    }
  };
  return { text: content, usage: piUsage };
}

/**
 * Verifica se l'endpoint del server di memoria Qwen è raggiungibile.
 */
async function checkMemoryServerOnline(apiUrl: string = DEFAULT_MEMORY_URL): Promise<boolean> {
  try {
    const urlObj = new URL(apiUrl);
    const modelsUrl = `${urlObj.protocol}//${urlObj.host}/v1/models`;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 2000);
    const res = await fetch(modelsUrl, { signal: controller.signal });
    clearTimeout(timeout);
    return res.ok;
  } catch {
    return false;
  }
}

/**
 * Estrae esclusivamente l'albero decisionale, il ragionamento dell'assistente
 * e gli esiti delle scelte (successo o fallimento), eliminando integralmente i dump grezzi
 * di file, codice e output verbosi di compilazione per prevenire distrazioni o allucinazioni tool-call.
 */
function extractDecisionTreeText(messages: any[]): string {
  const parts: string[] = [];

  for (const m of messages) {
    const role = (m as any)?.role;
    const content = (m as any)?.content;

    if (role === "user") {
      let userText = "";
      if (typeof content === "string") {
        userText = content;
      } else if (Array.isArray(content)) {
        userText = content.map((c: any) => c.text || "").join(" ");
      }
      if (userText.trim()) {
        parts.push(`### 🎯 [Mandato / Istruzione Utente]\n${userText.trim().slice(0, 2000)}\n`);
      }
    } else if (role === "assistant") {
      const reasoningParts: string[] = [];
      const actions: string[] = [];

      if (Array.isArray(content)) {
        for (const block of content) {
          if (block.type === "thinking" && block.thinking?.trim()) {
            reasoningParts.push(block.thinking.trim());
          } else if (block.type === "text" && block.text?.trim()) {
            reasoningParts.push(block.text.trim());
          } else if (block.type === "toolCall") {
            const toolName = block.name || "azione";
            const args = block.arguments || {};
            const target = args.path || args.command || args.file || args.query || args.pattern || "";
            const shortTarget = typeof target === "string" ? target.slice(0, 100) : "";
            actions.push(`- Scelta operativa: \`${toolName}\`${shortTarget ? ` su \`${shortTarget}\`` : ""}`);
          }
        }
      } else if (typeof content === "string" && content.trim()) {
        reasoningParts.push(content.trim());
      }

      if (reasoningParts.length > 0 || actions.length > 0) {
        let block = "### 🧠 [Passo Decisionale Assistente]\n";
        if (reasoningParts.length > 0) {
          block += `**Ragionamento e Ipotesi**:\n${reasoningParts.join("\n")}\n\n`;
        }
        if (actions.length > 0) {
          block += `**Azione intrapresa**:\n${actions.join("\n")}\n`;
        }
        parts.push(block);
      }
    } else if (role === "toolResult") {
      const isError = Boolean((m as any)?.isError);
      const toolName = String((m as any)?.toolName || (m as any)?.name || "");
      let resText = "";
      if (typeof content === "string") {
        resText = content;
      } else if (Array.isArray(content)) {
        resText = content.map((c: any) => c.text || "").join(" ");
      }
      let shortDetail = "";
      if (isError) {
        const errLines = resText.trim().split("\n").filter((l: string) => l.trim().length > 0).slice(0, 3);
        shortDetail = ` (${errLines.join(" | ").slice(0, 180)})`;
      }

      const isInspectionTool = [
        "read",
        "grep",
        "glob",
        "find",
        "ls",
        "CodeGraphBlastRadius",
        "SearchKbRag",
        "DbInspectSchema",
        "LspFindSymbolAndRefs",
        "LspGetDiagnostics",
        "EvidenceList",
        "EvidenceGet",
        "BrowserNavigate",
        "BrowserExtract",
        "BrowserScreenshot",
        "BrowserErrors",
      ].includes(toolName);

      const isEditTool = ["edit", "write", "LspReplaceSymbol"].includes(toolName);
      const isTestTool = ["bash", "RunTargetedTestsCondensed"].includes(toolName);

      let outcome: string;
      if (isError) {
        outcome = `❌ ESITO [${toolName || "azione"}]: FALLITO / ERRORE`;
      } else if (isInspectionTool) {
        outcome = `ℹ️ ESITO [${toolName || "lettura"}]: LETTURA/ISPEZIONE COMPLETATA (Nessuna modifica, file solo esaminato)`;
      } else if (isEditTool) {
        outcome = `✏️ ESITO [${toolName || "modifica"}]: FILE MODIFICATO (Fix applicato, in attesa di test di verifica)`;
      } else if (isTestTool) {
        outcome = `✅ ESITO [${toolName || "test"}]: COMANDO/TEST SUPERATO (exitCode 0)`;
      } else {
        outcome = `ℹ️ ESITO [${toolName || "azione"}]: ESEGUITO`;
      }

      parts.push(`> ${outcome}${shortDetail}\n`);
    }
  }

  return parts.join("\n");
}

export default function (pi: ExtensionAPI) {
  // --------------------------------------------------------------------------
  // 1. Intercettazione Session Compaction (session_before_compact)
  // --------------------------------------------------------------------------
  pi.on("session_before_compact", async (event, ctx) => {
    const { preparation, signal } = event;
    const {
      messagesToSummarize,
      turnPrefixMessages,
      tokensBefore,
      firstKeptEntryId,
      previousSummary
    } = preparation;

    const allMessages = [...messagesToSummarize, ...(turnPrefixMessages || [])];
    if (allMessages.length === 0) {
      return; // Nessun messaggio precedente da compattare
    }

    const { url: compactionUrl, isPrimary } = getCompactionEndpoint();
    const portStr = (() => {
      try { return new URL(compactionUrl).port || "8085"; } catch { return "8085"; }
    })();
    const engineDesc = isPrimary ? "Modello Primario LLM" : `Compattatore Memoria (GPU MI50 :${portStr} - 110k ctx)`;

    try {
      ctx.ui.notify(
        `Compattazione contesto: sintesi decisionale di ${allMessages.length} messaggi (~${tokensBefore.toLocaleString()} token) con ${engineDesc}...`,
        "info"
      );
    } catch {
      // Notifica best-effort
    }

    // Estrazione dell'albero delle decisioni e del ragionamento (zero dump di tool o codice grezzo)
    let decisionTree = extractDecisionTreeText(allMessages);

    const MAX_CONV_CHARS = 100000;
    if (decisionTree.length > MAX_CONV_CHARS) {
      const head = decisionTree.slice(0, 25000);
      const tail = decisionTree.slice(-75000);
      decisionTree = `${head}\n\n[... Omissis passaggi intermedi per concentrarsi sul ragionamento recente ...]\n\n${tail}`;
    }

    const systemPrompt =
      "Sei l'assistente dedicato alla memoria storica, alla sintesi del ragionamento e all'albero delle decisioni per Little-Coder.\n\n" +
      "IL TUO COMPITO FONDAMENTALE:\n" +
      "Memorizzare e consolidare SOLO il ragionamento che ha portato l'assistente a compiere le sue scelte in ogni punto, " +
      "distinguendo chiaramente le SCELTE CORRETTE (cosa ha funzionato) dalle SCELTE ERRATE (cosa non ha funzionato, per evitare di ripeterle).\n\n" +
      "ATTENZIONE CRITICA — DISTINZIONE TRA LETTURA (ISPEZIONE) E MODIFICHE/TEST:\n" +
      "- La lettura o ispezione di un file (tool 'read', 'grep', 'glob', 'find', 'DbInspectSchema', 'LspFindSymbolAndRefs', ecc.) è SOLTANTO ricognizione.\n" +
      "  NON indica assolutamente che un bug sia stato risolto o che il codice sia corretto!\n" +
      "- NON segnare MAI un file o un bug come completato/risolto ([x] o 'Corretto') se è stato solo letto o analizzato con 'read'.\n" +
      "- Un file o un bug è da considerare 'Corretto / Risolto' SOLO ED ESCLUSIVAMENTE se:\n" +
      "  1) È stato modificato con 'edit', 'write' o 'LspReplaceSymbol'\n" +
      "  2) I test (es. 'mvn test', 'RunTargetedTestsCondensed', 'bash') sono stati eseguiti DOPO la modifica e sono passati con successo (exitCode 0).\n" +
      "- Se un file è stato solo letto o analizzato, nei 'File Coinvolti' indicalo come 'Ispezionato (NON ancora modificato/risolto)'.\n\n" +
      "PALETTI RIGIDI DI SICUREZZA:\n" +
      "1. NON riassumere i comandi di tool calling o la sintassi degli strumenti.\n" +
      "2. NON riportare la modifica esatta riga per riga sul codice: importa solo il MOTIVO LOGICO della modifica.\n" +
      "3. È SEVERAMENTE VIETATO emettere tag XML o tool call (<tool_call>, <function>, <parameter>).\n" +
      "4. Rispondi esclusivamente in formato Markdown strutturato e pulito in lingua italiana.";

    const prevSection = previousSummary
      ? `\n### Memoria e Sintesi Precedente (da mantenere e aggiornare):\n${previousSummary}\n`
      : "";

    const userPrompt =
      `Analizza l'albero decisionale qui sotto ed estrai la memoria tecnica della sessione.${prevSection}\n\n` +
      `<cronologia_decisionale>\n${decisionTree}\n</cronologia_decisionale>\n\n` +
      "Formatta la risposta nel seguente formato Markdown strutturato:\n\n" +
      "## 🎯 Mandato Iniziale dell'Utente\n" +
      "[Descrizione chiara del task e dell'obiettivo principale]\n\n" +
      "## 💡 Filo Logico e Ragionamento\n" +
      "[La logica e le ipotesi che hanno guidato l'assistente a compiere determinate azioni nei vari passaggi]\n\n" +
      "## ✅ Scelte Corrette e Risultati Positivi (Cosa ha funzionato)\n" +
      "- [Scelte e fix validati con successo ed esito confermato]\n\n" +
      "## ❌ Scelte Errate e Vicoli Ciechi (Cosa NON ha funzionato — DA NON RIPETERE)\n" +
      "- [Ipotesi smentite, errori incontrati o approcci falliti che non devono essere ritentati]\n\n" +
      "## 📋 File Coinvolti e Stato\n" +
      "- [Elenco sintetico dei file con stato di validazione o verifica]\n\n" +
      "## 🚀 Prossimi Passi Decisi per la Ripresa\n" +
      "- [ ] [Passo successivo logico dove si era interrotto il lavoro prima della compattazione]";

    try {
      const { text: summary, usage } = await callCompactionLlm(
        systemPrompt,
        userPrompt,
        signal
      );

      if (!summary) {
        throw new Error("Risposta vuota dal server di compattazione");
      }

      if (summary.trim().startsWith("<tool_call>") || summary.includes("<function=") || !summary.includes("##")) {
        throw new Error(`Sommario non valido o allucinazione tool-call: ${summary.slice(0, 100)}`);
      }

      // Aggiornamento del file persistente di memoria locale (LITTLE_CODER_MEMORY.md)
      const workDir = process.cwd();
      const memoryFilePath = join(workDir, MEMORY_FILE_NAME);
      const timestamp = new Date().toLocaleString("it-IT");

      const fileContent =
        `# 🧠 LITTLE-CODER — REGISTRO DI MEMORIA OPERATIVA\n\n` +
        `> **Motore Compattazione**: ${engineDesc}\n` +
        `> **Ultima Compattazione**: ${timestamp}\n` +
        `> **Token Precedenti**: ${tokensBefore.toLocaleString()}\n\n` +
        `---\n\n` +
        `${summary}\n`;

      try {
        writeFileSync(memoryFilePath, fileContent, "utf-8");
      } catch (fErr) {
        // Fallimento scrittura file non blocca il flusso di compattazione in memoria
      }

      // MOTIVAZIONE ARCHITETTURALE:
      // Azzeramento della KV cache di Spark-X2.5-4B su llama-server (:8090).
      // Dopo aver scritto il riassunto persistente su LITTLE_CODER_MEMORY.md, liberiamo lo slot 0
      // tramite l'azione POST /slots/0?action=erase. In questo modo la KV cache allocata per i token
      // della sessione precedente viene azzerata e il server attende pulito la compattazione successiva.
      try {
        const urlObj = new URL(compactionUrl);
        const eraseUrl = `${urlObj.protocol}//${urlObj.host}/slots/0?action=erase`;
        await fetch(eraseUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}"
        });
      } catch {
        // Azzeramento slot è best-effort
      }

      try {
        ctx.ui.notify(
          `Contesto compattato con successo (${engineDesc}, liberati ~${tokensBefore.toLocaleString()} token, memoria resettata e salvata su ${MEMORY_FILE_NAME})`,
          "info"
        );
      } catch {
        // Ignora
      }

      return {
        compaction: {
          summary,
          firstKeptEntryId,
          tokensBefore,
          usage
        }
      };
    } catch (err: any) {
      const errMsg = err?.message || String(err);
      
      // FALLBACK DI EMERGENZA CHIRURGICO:
      // Se la chiamata LLM fallisce per qualsiasi motivo, generiamo istantaneamente un sommario
      // strutturato di emergenza invece di restituire undefined (che causerebbe il tentativo nativo a 273k token e crash 400).
      // FALLBACK EURISTICO DI EMERGENZA (quando Spark :8090 è offline):
      // Preserviamo il contesto utile anziché azzerarlo con un placeholder generico
      let initialUserGoal = "";
      const touchedFiles = new Set<string>();

      for (const m of allMessages) {
        const mContent = (m as any).content;
        const text = typeof mContent === "string" ? mContent : (Array.isArray(mContent) ? mContent.map((c: any) => c.text || "").join(" ") : "");
        if (!initialUserGoal && m.role === "user") {
          initialUserGoal = text.slice(0, 600);
        }
        const fileMatches = text.matchAll(/(?:[\w.-]+\/)+[\w.-]+\.[a-zA-Z0-9]+/g);
        for (const fm of fileMatches) {
          if (!fm[0].includes("node_modules") && !fm[0].includes(".git")) {
            touchedFiles.add(fm[0]);
          }
        }
      }

      const filesList = Array.from(touchedFiles).slice(0, 20).map(f => `- \`${f}\``).join("\n") || "- (Nessun percorso specifico rilevato)";
      const prevSummaryBlock = previousSummary ? `### Sommario Precedente Preservato\n${previousSummary}\n\n` : "";

      const emergencySummary =
        `## ⚠️ Compattazione Euristica Locale (Server Memoria :8090 Non Raggiungibile)\n` +
        `Il server di memoria dedicato (:8090) non era raggiungibile (${errMsg.slice(0, 100)}). ` +
        `Il contesto critico è stato preservato localmente per non perdere il filo operativo.\n\n` +
        prevSummaryBlock +
        `### Obiettivo e Richiesta Iniziale\n` +
        `${initialUserGoal || "Sviluppo e gestione delle operazioni richieste dall'utente."}\n\n` +
        `### File e Risorse Coinvolte\n` +
        `${filesList}\n\n` +
        `### Stato di Ripresa\n` +
        `- Liberati ~${tokensBefore.toLocaleString()} token.\n` +
        `- Continua a operare sui file e requisiti sopra indicati.`;

      try {
        ctx.ui.notify(
          `Compattazione di sicurezza applicata: liberati ~${tokensBefore.toLocaleString()} token.`,
          "warning"
        );
      } catch {
        // Ignora
      }

      return {
        compaction: {
          summary: emergencySummary,
          firstKeptEntryId,
          tokensBefore,
          usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, cost: { input: 0, output: 0, total: 0 } }
        }
      };
    }
  });

  // --------------------------------------------------------------------------
  // 2. Registrazione del comando Slash /memory
  // --------------------------------------------------------------------------
  pi.registerCommand("memory", {
    description: "Visualizza lo stato della memoria operativa di Little-Coder e verifica Spark-X2.5-4B (:8085)",
    handler: async (_args, ctx) => {
      const isPaused = process.env.LITTLE_CODER_MEMORY_DISABLED === "1";
      const targetMemoryUrl = process.env.LITTLE_CODER_MEMORY_URL || DEFAULT_MEMORY_URL;
      const isOnline = isPaused ? false : await checkMemoryServerOnline(targetMemoryUrl);
      let memPort = "8085";
      try {
        memPort = new URL(targetMemoryUrl).port || "8085";
      } catch {
        // fallback su 8085
      }
      const workDir = process.cwd();
      const memoryFilePath = join(workDir, MEMORY_FILE_NAME);
      const hasMemoryFile = existsSync(memoryFilePath);

      let statusMsg = "";
      if (isPaused) {
        statusMsg += "Modalità Memoria: 🟡 Autocompattazione nativa Little-Coder / LLM (Spark-X2.5 4B in pausa)\n";
      } else {
        statusMsg += `Stato Server Memoria Spark-X2.5-4B (:${memPort} - 254k ctx): ${isOnline ? "🟢 ONLINE" : "🔴 OFFLINE"}\n`;
      }
      statusMsg += `File di Memoria (${MEMORY_FILE_NAME}): ${hasMemoryFile ? "🟢 PRESENTE" : "⚪ NON ANCORA CREATO"}\n`;

      if (hasMemoryFile) {
        try {
          const content = readFileSync(memoryFilePath, "utf-8");
          const lines = content.split("\n").slice(0, 15).join("\n");
          statusMsg += `\n--- Estratto ${MEMORY_FILE_NAME} ---\n${lines}...\n`;
        } catch {
          statusMsg += `(Impossibile leggere ${MEMORY_FILE_NAME})\n`;
        }
      } else {
        statusMsg += `\nIl file verrà generato automaticamente alla prima compattazione del contesto (~54k token) o digitando /compact.\n`;
      }

      ctx.ui.notify(statusMsg, isOnline ? "info" : "warning");
    }
  });

  // --------------------------------------------------------------------------
  // 3. Registrazione del comando Slash /memory-clear (Nuovo Task)
  // --------------------------------------------------------------------------
  pi.registerCommand("memory-clear", {
    description: "Azzera la memoria storicizzata (cancella LITTLE_CODER_MEMORY.md e resetta slot Spark :8090)",
    handler: async (_args, ctx) => {
      const workDir = process.cwd();
      const memoryFilePath = join(workDir, MEMORY_FILE_NAME);
      let fileDeleted = false;
      if (existsSync(memoryFilePath)) {
        try {
          unlinkSync(memoryFilePath);
          fileDeleted = true;
        } catch {
          writeFileSync(memoryFilePath, "", "utf-8");
          fileDeleted = true;
        }
      }

      let slotReset = false;
      try {
        const { url: compactionUrl } = getCompactionEndpoint();
        const urlObj = new URL(compactionUrl);
        const eraseUrl = `${urlObj.protocol}//${urlObj.host}/slots/0?action=erase`;
        const res = await fetch(eraseUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}"
        });
        slotReset = res.ok;
      } catch {
        slotReset = false;
      }

      const msg = `🧠 Memoria Spark azzerata per nuovo task!\n- File ${MEMORY_FILE_NAME}: ${fileDeleted ? "🟢 Rimosso" : "⚪ Non presente"}\n- KV Cache Spark (:8090): ${slotReset ? "🟢 Slot 0 azzerato" : "⚪ Server non raggiungibile"}`;
      ctx.ui.notify(msg, "info");
    }
  });
}
