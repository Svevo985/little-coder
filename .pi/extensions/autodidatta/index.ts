import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import {
  runAutodidattaPipeline,
  shouldTriggerAutodidatta,
  resolveProbeLogs,
  resolveSkillMasterPath,
  resolveLlmGuidePath,
  resetProbeLogs,
  type AutodidattaRunResult
} from "./autodidatta.ts";
import { existsSync, statSync } from "node:fs";
import { execFile } from "node:child_process";
import { join } from "node:path";
import { homedir } from "node:os";

/**
 * Invia il report standardizzato della run su Telegram (modello, prefill, decode, cicli, tool KO, bug X/Y).
 * Si attiva esattamente al confine in cui il ruolo Critic termina e parte il ruolo Autodidatta.
 */
function sendTelegramRunReport(cwd: string) {
  const scriptCandidates = [
    "/home/user/.local/bin/send_run_report.py",
    join(homedir(), ".local", "bin", "send_run_report.py"),
  ];
  for (const script of scriptCandidates) {
    if (existsSync(script)) {
      try {
        const child = execFile("python3", [script, "--cwd", cwd], {
          timeout: 25000,
          env: process.env,
        });
        child.on("error", () => {});
        return;
      } catch {
        // Fallback resiliente
      }
    }
  }
}

/**
 * ============================================================================
 * ESTENSIONE AUTODIDATTA PER LITTLE-CODER
 * ============================================================================
 * 
 * Ruolo Autodidatta (Context Master & Meta-Apprendimento, in coda a tutti):
 * - Entra in azione al termine di qualsiasi task dopo il completamento o l'approvazione finale
 *   del Critic ("tutto a posto / lavoro completato" o "VERDICT: APPROVATO").
 * - Modalità post-task asincrona/batch.
 * - Esegue la pipeline a 3 fasi:
 *   * Fase A: Analisi errori tool e aggiornamento di 'Skill Master' con schede operative few-shot.
 *   * Fase B: Analisi cicli eccessivi e aggiornamento di 'LLM Guide' con chiarimenti architetturali/dominio.
 *   * Fase C: Sbianchettamento e reset completo dei file di log delle sonde per evitare riprocessamenti.
 * ============================================================================
 */

export default function (pi: ExtensionAPI) {
  let lastRunResult: AutodidattaRunResult | null = null;

  // 1. Hook su agent_end: al termine del loop dell'agente o approvazione del Critic
  pi.on("agent_end", async (event, ctx) => {
    const cwd = ctx?.cwd || process.cwd();

    // Notifica Telegram standardizzata: parte appena il Critical finisce e inizia l'Autodidatta
    try {
      sendTelegramRunReport(cwd);
    } catch {
      // Non bloccare mai il ciclo principale
    }

    // L'Autodidatta è il 5° ruolo (in coda a tutti i percorsi: Code Dev, Docs, Audit, Query):
    // intercetta la fine del task, analizza i log diagnostici delle sonde, produce fix
    // e conclude con lo sbianchettamento dei file sonde.
    if (shouldTriggerAutodidatta(event?.messages || [], cwd)) {
      try {
        const result = runAutodidattaPipeline({ cwd });
        lastRunResult = result;

        // Notifica protetta per la TUI: mai usare console.log quando ctx.hasUI è attivo,
        // altrimenti la scrittura grezza su stdout corrompe il buffer cursore di pi-tui,
        // provocando duplicazioni visive (doppio divider, doppio cursore e collisione con sys-widget-live).
        const notifySummary = [
          "🎓 [RUOLO 5: AUTODIDATTA] META-APPRENDIMENTO POST-TASK COMPLETATO",
          ` • Sonde Spazzolate : tool_failures.jsonl / excessive_turns.jsonl`,
          ` • Errori Tool KO   : ${result.toolFailuresProcessed} elaborati (+${result.operationalCardsAdded} schede operative in Skill Master)`,
          ` • Cicli / Loop KO  : ${result.excessiveCyclesProcessed} elaborati (+${result.guideEntriesAdded} chiarimenti in LLM Guide)`,
          ` • Sbianchettamento : ${result.logsCleared.length} file di log sonde resettati a 0 byte`,
          ` • Log Persistente  : ${result.autodidattaLogPath}`
        ].join("\n");

        if (ctx?.hasUI) {
          ctx?.ui?.notify?.(notifySummary, "info");
        } else {
          console.log("\n" + notifySummary + "\n");
        }
      } catch (err: any) {
        // L'Autodidatta opera in sicurezza e non deve mai bloccare il flusso principale
      }
    }
  });

  // 2. Comando Slash TUI/CLI: /autodidatta per esecuzione e ispezione manuale
  const autodidattaCommandHandler = async (args: string, ctx: any) => {
    const input = (args || "").trim().toLowerCase();
    const cwd = ctx?.cwd || process.cwd();

    if (!input || input === "run" || input === "learn" || input === "exec") {
      try {
        sendTelegramRunReport(cwd);
      } catch {}
      const result = runAutodidattaPipeline({ cwd });
      lastRunResult = result;
      if (ctx?.hasUI) {
        ctx?.ui?.notify?.(result.summary, "info");
      } else {
        console.log("\n" + result.summary + "\n");
      }
      return;
    }

    if (input === "status" || input === "info") {
      const probePaths = resolveProbeLogs(cwd);
      const skillMaster = resolveSkillMasterPath(cwd);
      const llmGuide = resolveLlmGuidePath(cwd);

      const checkFileStatus = (p: string) => {
        if (!existsSync(p)) return "non presente";
        const size = statSync(p).size;
        return `${size} byte`;
      };

      const statusLines = [
        "╔════════════════════════════════════════════════════════════════════════════════╗",
        "║             🎓 LITTLE-CODER — STATO RUOLO AUTODIDATTA & SONDE                 ║",
        "╚════════════════════════════════════════════════════════════════════════════════╝",
        "File Target di Meta-Apprendimento:",
        `  • Skill Master: ${skillMaster} [${checkFileStatus(skillMaster)}]`,
        `  • LLM Guide:    ${llmGuide} [${checkFileStatus(llmGuide)}]`,
        "",
        "Canali di Input Sonde (Tool KO):",
        ...probePaths.toolKoLogs.map(p => `  • ${p} [${checkFileStatus(p)}]`),
        "",
        "Canali di Input Sonde (Cicli Eccessivi & Loop):",
        ...probePaths.cycleLoopLogs.map(p => `  • ${p} [${checkFileStatus(p)}]`),
        "",
        lastRunResult
          ? `Ultima Esecuzione Pipeline:\n  • Schede aggiunte: ${lastRunResult.operationalCardsAdded}\n  • Chiarimenti aggiunti: ${lastRunResult.guideEntriesAdded}\n  • Log resettati: ${lastRunResult.logsCleared.length}\n  • File log autodidatta: ${lastRunResult.autodidattaLogPath}`
          : "Nessuna esecuzione ancora registrata nella sessione attiva.",
        "════════════════════════════════════════════════════════════════════════════════"
      ].join("\n");

      ctx?.ui?.notify?.(statusLines, "info");
      return;
    }

    if (input === "reset" || input === "clear" || input === "sbianchetta") {
      const cleared = resetProbeLogs(cwd);
      ctx?.ui?.notify?.(
        `🧹 [Autodidatta] Sbianchettamento effettuato:\n` +
        (cleared.length > 0 ? cleared.map(c => `  • Resettato: ${c}`).join("\n") : "  • Nessun log da azzerare."),
        "info"
      );
      return;
    }

    ctx?.ui?.notify?.(
      "Uso del comando /autodidatta:\n" +
      "  • /autodidatta run       -> Esegue subito la pipeline (Fase A, B, C)\n" +
      "  • /autodidatta status    -> Mostra stato file sonde, Skill Master e LLM Guide\n" +
      "  • /autodidatta reset     -> Esegue il reset/sbianchettamento immediato dei log sonde",
      "warning"
    );
  };

  pi.registerCommand("autodidatta", {
    description: "Gestione e monitoraggio del ruolo Autodidatta (meta-apprendimento post-task e reset sonde)",
    handler: autodidattaCommandHandler
  });
}
