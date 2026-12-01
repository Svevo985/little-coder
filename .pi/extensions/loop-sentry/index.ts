import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { harnessIntervention } from "../_shared/intervention.ts";
import * as fs from "node:fs";
import * as path from "node:path";
import * as os from "node:os";
import { restoreShadowCheckpoint } from "../_shared/shadow-checkpoints.ts";
import {
  findLatestBlackboardRun,
  loadBlackboardArtifact,
  saveBlackboardArtifact,
  ARTIFACT_NAMES,
  type Verdict,
} from "../_shared/blackboard.ts";
import { getActivePhase, isImplementationOrVerifyPhase, type LCPhase } from "../_shared/session-phase.ts";

const SIGNATURE_WINDOW = 16;

interface LoopState {
  consecutiveBashFailures: number;
  lastBashErrorSnippet: string;
  lastFailingTarget: string;
  consecutiveTargetEdits: number;
  lastEditedPath: string;
  lastToolSignature: string;
  identicalToolCallCount: number;
  recentSignatures: string[];
  consecutiveBlockedMutations: number;
  lastObservedPhase: LCPhase | null;
  consecutiveSameErrorCount: number;
  consecutivePathTypoCount: number;
  // Memorizza l'ultima signature eseguita e il relativo errore/output per fornirli al modello in caso di loop
  lastExecutedSig: string;
  lastToolResultBySig: Record<string, string>;
}

const state: LoopState = {
  consecutiveBashFailures: 0,
  lastBashErrorSnippet: "",
  lastFailingTarget: "",
  consecutiveTargetEdits: 0,
  lastEditedPath: "",
  lastToolSignature: "",
  identicalToolCallCount: 0,
  recentSignatures: [],
  consecutiveBlockedMutations: 0,
  lastObservedPhase: null,
  consecutiveSameErrorCount: 0,
  consecutivePathTypoCount: 0,
  lastExecutedSig: "",
  lastToolResultBySig: {},
};

const BROWSER_OBSERVE_TOOLS = new Set([
  "browserextract",
  "browsersnapshot",
  "browsererrors",
  "browserscreenshot",
  "browsertabs",
]);

const BROWSER_ACTION_TOOLS = new Set([
  "browsernavigate",
  "browserclick",
  "browsertype",
  "browserselect",
  "browserscroll",
  "browserback",
  "browserhistory",
  "browserevaluate",
]);

// Scrive su stderr solo in modalità headless per non corrompere il buffer cursore di pi-tui
function writeStderrIfHeadless(ctx: any, message: string): void {
  if (ctx?.hasUI) return;
  process.stderr.write(message);
}

// Rimuove dalle firme recenti le chiamate di osservazione browser (o una firma specifica andata a buon fine)
function clearBrowserObserveSignatures(specificSig?: string): void {
  state.recentSignatures = state.recentSignatures.filter((sig) => {
    if (specificSig && sig === specificSig) return false;
    const colonIdx = sig.indexOf(":");
    const name = (colonIdx === -1 ? sig : sig.slice(0, colonIdx)).toLowerCase();
    return !BROWSER_OBSERVE_TOOLS.has(name);
  });
}

function resetState() {
  state.consecutiveBashFailures = 0;
  state.lastBashErrorSnippet = "";
  state.lastFailingTarget = "";
  state.consecutiveTargetEdits = 0;
  state.lastEditedPath = "";
  state.lastToolSignature = "";
  state.identicalToolCallCount = 0;
  state.recentSignatures = [];
  state.consecutiveBlockedMutations = 0;
  state.lastObservedPhase = getActivePhase();
  state.consecutiveSameErrorCount = 0;
  state.consecutivePathTypoCount = 0;
  state.lastExecutedSig = "";
  state.lastToolResultBySig = {};
}

async function attemptShadowRollback(ctx: any, reason: string): Promise<boolean> {
  const run = findLatestBlackboardRun(ctx.cwd);
  if (!run) return false;

  const verdict = loadBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT);
  const checkpointRef = verdict?.lastCheckpointRef;
  if (!checkpointRef) return false;

  const ok = await restoreShadowCheckpoint(ctx.cwd, checkpointRef);
  if (ok) {
    const forbidden = verdict.forbiddenApproaches || [];
    forbidden.push(`Approccio interrotto: ${reason} su ${state.lastEditedPath || state.lastFailingTarget || "codice"}`);

    saveBlackboardArtifact<Verdict>(run, ARTIFACT_NAMES.VERDICT, {
      ...verdict,
      status: "FAIL",
      condensed_root_cause:
        `⚠️ [ROLLBACK AUTOMATICO LOOP SENTRY]: Rilevato stallo o errore ripetuto per 2 iterazioni consecutive (${reason}). ` +
        `I file sorgente sono stati ripristinati al checkpoint pulito ${checkpointRef.slice(0, 8)}. ` +
        `È SEVERAMENTE VIETATO ripetere lo stesso approccio: verifica i contratti in 02_execution_plan.json e adotta una strategia alternativa.`,
      forbiddenApproaches: forbidden,
      retry_count: (verdict.retry_count || 0) + 1,
    });

    harnessIntervention(
      ctx,
      `loop-sentry: 2 consecutive failures detected. Rolled back to checkpoint ${checkpointRef.slice(0, 8)}.`
    );
    return true;
  }
  return false;
}

function getMaxFailures(): number {
  const envVal = process.env.LITTLE_CODER_LOOP_MAX_FAILURES;
  if (envVal) {
    const parsed = parseInt(envVal, 10);
    if (Number.isFinite(parsed) && parsed > 0) return parsed;
  }
  return 4;
}

function getMaxEdits(): number {
  const envVal = process.env.LITTLE_CODER_LOOP_MAX_EDITS;
  if (envVal) {
    const parsed = parseInt(envVal, 10);
    if (Number.isFinite(parsed) && parsed > 0) return parsed;
  }
  return 5;
}

function getMaxBlockedMutations(): number {
  const envVal = process.env.LITTLE_CODER_LOOP_MAX_BLOCKED_MUTATIONS;
  if (envVal) {
    const parsed = parseInt(envVal, 10);
    if (Number.isFinite(parsed) && parsed > 0) return parsed;
  }
  return 4;
}

function logSentryEvent(reason: string, details: Record<string, unknown>) {
  try {
    const logDir = path.join(os.homedir(), ".pi", "agent", "logs");
    fs.mkdirSync(logDir, { recursive: true });
    const logFile = path.join(logDir, "loop_sentry.log");
    const entry = {
      timestamp: new Date().toISOString(),
      reason,
      ...details,
    };
    fs.appendFileSync(logFile, JSON.stringify(entry) + "\n", "utf-8");
  } catch {
    // Best-effort
  }
}

function extractContentText(content: any): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object" && typeof part.text === "string") {
          return part.text;
        }
        return "";
      })
      .join("\n");
  }
  return "";
}

function extractFailingTarget(text: string): string {
  const match = text.match(/([a-zA-Z0-9_\-\/.]+\.(?:java|ts|js|py|cpp|c|go|rs|kt))(?::|\[|\s)/);
  if (match) return match[1];
  return "";
}

function isMutationBlockedResult(text: string, isError: boolean): boolean {
  if (isError) return true;
  return (
    text.includes("BLOCCO PLANNER") ||
    text.includes("LOCK TEST TDD") ||
    text.includes("ROLE ARSENAL GATE") ||
    text.includes("Write refused") ||
    text.includes("Edit refused") ||
    text.includes("Edit blocked") ||
    text.includes("Could not find the exact text")
  );
}

export default function (pi: ExtensionAPI) {
  if (process.env.LITTLE_CODER_NO_LOOP_SENTRY === "1") {
    return;
  }

  pi.on("session_start", async () => {
    resetState();
  });

  // Preserve loop memory across turns of the same phase so alternating
  // multi-turn loops cannot evade detection. Only clear mutation-block streak
  // when the workflow actually transitions to a new phase (e.g. PLANNER -> CODER).
  pi.on("before_agent_start", async () => {
    const currentPhase = getActivePhase();
    if (state.lastObservedPhase !== null && state.lastObservedPhase !== currentPhase) {
      state.consecutiveBlockedMutations = 0;
      state.recentSignatures = [];
      state.identicalToolCallCount = 0;
      state.lastToolSignature = "";
    }
    state.lastObservedPhase = currentPhase;
  });

  pi.on("tool_call", async (event, ctx) => {
    const toolName = String((event as any).toolName ?? "");
    const input = (event as any).input ?? {};
    let sig = "";
    try {
      sig = `${toolName}:${JSON.stringify(input)}`;
    } catch {
      sig = toolName;
    }

    if (sig === state.lastToolSignature) {
      state.identicalToolCallCount++;
    } else {
      state.lastToolSignature = sig;
      state.identicalToolCallCount = 1;
    }

    state.lastExecutedSig = sig;
    state.recentSignatures.push(sig);
    if (state.recentSignatures.length > SIGNATURE_WINDOW) {
      state.recentSignatures.shift();
    }
    const windowRepeats = state.recentSignatures.filter((s) => s === sig).length;
    const repeats = Math.max(state.identicalToolCallCount, windowRepeats);

    // Al 3° e 4° tentativo identico non fermiamo l'agente: blocchiamo solo l'esecuzione del tool
    // restituendo al modello un feedback esplicito con l'ultimo errore per fargli cambiare strategia.
    if (repeats >= 3 && repeats < 5) {
      const lastErr = state.lastToolResultBySig[sig] || state.lastBashErrorSnippet || "";
      const errSection = lastErr
        ? `\n\nUltimo errore/output del tool:\n${lastErr}`
        : "";
      const feedbackMsg =
        `ANTI-LOOP FEEDBACK (${repeats}/4): ti stai alluppando! Hai già provato questa stessa chiamata identica a '${toolName}' ` +
        `e non sta funzionando. NON ripeterla con gli stessi parametri: analizza il problema e trova un'altra strada ` +
        `(cambia approccio, verifica i file con 'read'/'grep', oppure usa un tool/comando diverso).` +
        errSection;
      writeStderrIfHeadless(ctx, `\n⚠️ [LOOP SENTRY FEEDBACK] Bloccata chiamata ripetuta (${repeats}x) a ${toolName}, inviato feedback al modello.\n`);
      logSentryEvent("identical_tool_call_feedback", {
        toolName,
        consecutive: state.identicalToolCallCount,
        windowRepeats,
        hasErrorSnippet: Boolean(lastErr),
      });
      return { block: true, reason: feedbackMsg };
    }

    // Solo se il modello ignora anche i feedback precedenti (>= 5 tentativi identici) arresta l'agente
    if (repeats >= 5) {
      const alertMsg =
        `LITTLE CODER STOP PER LOOP: chiamata tool identica ripetuta ${repeats} volte (${toolName}) nonostante i feedback anti-loop. ` +
        `Arresto immediato dell'agente per bloccare loop infinito e spreco di risorse!`;
      harnessIntervention(ctx, alertMsg);
      writeStderrIfHeadless(ctx, `\n🛑 [LOOP SENTRY ALERT] ${alertMsg}\n\n`);
      logSentryEvent("identical_tool_call_loop", {
        toolName,
        consecutive: state.identicalToolCallCount,
        windowRepeats,
      });
      ctx.abort();
      return;
    }

    const lowTool = toolName.toLowerCase();
    if (lowTool === "edit" || lowTool === "lspreplacesymbol") {
      const p = String(input.path ?? input.file_path ?? input.filePath ?? "");
      if (p) {
        if (p === state.lastEditedPath) {
          state.consecutiveTargetEdits++;
          if (isImplementationOrVerifyPhase() && state.consecutiveTargetEdits >= 2) {
            const rolledBack = await attemptShadowRollback(
              ctx,
              `modifiche consecutive ripetute sullo stesso file (${path.basename(p)})`
            );
            if (rolledBack) {
              state.consecutiveTargetEdits = 0;
            }
          }
          const maxEdits = getMaxEdits();
          if (state.consecutiveTargetEdits >= maxEdits) {
            const alertMsg =
              `LITTLE CODER STOP PER LOOP: rilevato loop di modifiche ripetute su ${path.basename(p)} ` +
              `(${state.consecutiveTargetEdits} modifiche consecutive senza alcun test/build verde). ` +
              `Arresto immediato dell'agente!`;
            harnessIntervention(ctx, alertMsg);
            writeStderrIfHeadless(ctx, `\n🛑 [LOOP SENTRY ALERT] ${alertMsg}\n\n`);
            logSentryEvent("repeated_edit_loop", {
              file: p,
              edits: state.consecutiveTargetEdits,
              failures: state.consecutiveBashFailures,
            });
            ctx.abort();
            return;
          }
        } else {
          state.lastEditedPath = p;
          state.consecutiveTargetEdits = 1;
        }
      }
    }
  });

  pi.on("tool_result", async (event, ctx) => {
    const toolName = String((event as any).toolName ?? "").toLowerCase();
    // Salva l'ultimo errore/output della chiamata corrente così da poterlo girare al modello se entra in loop
    const rawText = extractContentText((event as any).content).trim();
    const isToolErr = Boolean((event as any).isError) || rawText.startsWith("Error navigating") || rawText.startsWith("Error clicking") || rawText.startsWith("Error evaluating");
    if (state.lastExecutedSig && rawText) {
      state.lastToolResultBySig[state.lastExecutedSig] = rawText.slice(0, 500);
    }
    // Se un tool di osservazione/navigazione browser ha successo, o se è stata eseguita un'azione/modifica
    // che cambia lo stato della pagina o del codice, ripulisce le firme browser per evitare falsi loop E2E.
    if (!isToolErr) {
      if (BROWSER_OBSERVE_TOOLS.has(toolName) || BROWSER_ACTION_TOOLS.has(toolName)) {
        state.recentSignatures = state.recentSignatures.filter((s) => s !== state.lastExecutedSig);
        if (state.lastToolSignature === state.lastExecutedSig) {
          state.identicalToolCallCount = 0;
        }
      }
      if (BROWSER_ACTION_TOOLS.has(toolName) || toolName === "edit" || toolName === "write") {
        clearBrowserObserveSignatures();
      }
    }

    if (toolName === "edit" || toolName === "write" || toolName === "lspreplacesymbol") {
      const isError = Boolean((event as any).isError);
      const text = extractContentText((event as any).content);
      if (isMutationBlockedResult(text, isError)) {
        state.consecutiveBlockedMutations++;
        if (toolName === "edit") {
          state.consecutiveTargetEdits++;
        }

        if (state.consecutiveBlockedMutations === 2) {
          const isPlannerLock = text.includes("BLOCCO PLANNER");
          harnessIntervention(
            ctx,
            isPlannerLock
              ? `🛑 [LOOP SENTRY]: Hai colpito 2 blocchi PLANNER consecutivi. NON ritentare 'edit'/'write' su file applicativi: emetti prima SPEC_PACKET.md o CommitPlannerSpecAndRedGate per passare a CODER!`
              : `🛑 [LOOP SENTRY]: 2 tentativi di modifica consecutivi bloccati/falliti. Usa 'read' per verificare il contenuto esatto o verifica i permessi della fase attiva.`
          );
        }

        const maxBlocked = getMaxBlockedMutations();
        if (state.consecutiveBlockedMutations >= maxBlocked) {
          const alertMsg =
            `LITTLE CODER STOP PER LOOP: ${state.consecutiveBlockedMutations} tentativi consecutivi di modifica ` +
            `bloccati o falliti (fase=${getActivePhase()}). Arresto immediato per evitare loop infinito!`;
          harnessIntervention(ctx, alertMsg);
          writeStderrIfHeadless(ctx, `\n🛑 [LOOP SENTRY ALERT] ${alertMsg}\n\n`);
          logSentryEvent("blocked_mutation_loop", {
            phase: getActivePhase(),
            toolName,
            blockedCount: state.consecutiveBlockedMutations,
            snippet: text.slice(0, 300),
          });
          ctx.abort();
          return;
        }
      } else {
        state.consecutiveBlockedMutations = 0;
        if (toolName === "edit") {
          state.consecutiveTargetEdits = 0;
        }
      }
    }

    if (toolName === "bash" || toolName === "runtargetedtestscondensed") {
      const isError = Boolean((event as any).isError);
      const text = extractContentText((event as any).content);

      const isCompiledSuccessfully =
        text.includes("VERDICT: GREEN_LIGHT") ||
        text.includes("Tests run:") ||
        text.includes("BUILD SUCCESS") ||
        text.includes("Compilazione superata con successo") ||
        (!isError && !text.includes("[ERROR]"));

      if (isCompiledSuccessfully) {
        state.consecutiveBashFailures = 0;
        state.consecutiveTargetEdits = 0;
        state.consecutiveBlockedMutations = 0;
        state.lastFailingTarget = "";
        return;
      }

      const hasCompileOrTestError =
        isError ||
        text.includes("[ERROR] COMPILATION ERROR") ||
        text.includes("Compilation failure") ||
        text.includes("cannot find symbol") ||
        text.includes("no suitable method found") ||
        text.includes("incompatible types") ||
        text.includes("SyntaxError:") ||
        text.includes("ReferenceError:") ||
        text.includes("TypeError:");

      const isPathTypo =
        text.includes("cd: troppi argomenti") ||
        text.includes("File o directory non esistente") ||
        text.includes("No such file or directory") ||
        text.includes("can't open file");

      if (isPathTypo) {
        state.consecutivePathTypoCount++;
        if (state.consecutivePathTypoCount >= 3) {
          harnessIntervention(
            ctx,
            `🛑 [LOOP SENTRY]: Rilevati ${state.consecutivePathTypoCount} errori di percorsi non trovati. Usa ESCLUSIVAMENTE percorsi relativi validi verificati con i tool di ricerca (es. 'find', 'glob') e leggi con 'read'.`,
          );
        }
        const maxPathTypos = Math.max(20, getMaxFailures() * 2);
        if (isImplementationOrVerifyPhase() && state.consecutivePathTypoCount >= maxPathTypos) {
          const alertMsg =
            `LITTLE CODER STOP PER LOOP: rilevato loop di percorsi inesistenti ` +
            `(${state.consecutivePathTypoCount} tentativi falliti consecutivi). Arresto immediato dell'agente!`;
          harnessIntervention(ctx, alertMsg);
          writeStderrIfHeadless(ctx, `\n🛑 [LOOP SENTRY ALERT] ${alertMsg}\n\n`);
          logSentryEvent("path_typo_loop", { count: state.consecutivePathTypoCount });
          ctx.abort();
          return;
        }
      } else {
        state.consecutivePathTypoCount = 0;
      }

      if (hasCompileOrTestError && !isPathTypo) {
        state.consecutiveBashFailures++;
        const target = extractFailingTarget(text);
        if (target) state.lastFailingTarget = target;
        const errSnippet = text.slice(0, 300);

        if (state.lastBashErrorSnippet === errSnippet) {
          state.consecutiveSameErrorCount++;
          if (isImplementationOrVerifyPhase() && state.consecutiveSameErrorCount >= 2) {
            await attemptShadowRollback(
              ctx,
              "stesso errore di test o compilazione ripetuto per 2 tentativi consecutivi"
            );
            state.consecutiveSameErrorCount = 0;
          }
        } else {
          state.lastBashErrorSnippet = errSnippet;
          state.consecutiveSameErrorCount = 1;
        }

        const maxFailures = getMaxFailures();
        if (state.consecutiveBashFailures >= maxFailures) {
          const alertMsg =
            `LITTLE CODER STOP PER LOOP: rilevato loop di compilazione/errore ` +
            `(${state.consecutiveBashFailures} tentativi falliti consecutivi su: ` +
            `${state.lastFailingTarget || "progetto"}). ` +
            `Arresto immediato di Little-Coder per prevenire consumo anomalo di token ed energia!`;
          harnessIntervention(ctx, alertMsg);
          writeStderrIfHeadless(ctx, `\n🛑 [LOOP SENTRY ALERT] ${alertMsg}\n\n`);
          logSentryEvent("compilation_loop", {
            failures: state.consecutiveBashFailures,
            target: state.lastFailingTarget,
            snippet: state.lastBashErrorSnippet,
          });
          ctx.abort();
          return;
        }
      } else if (!isError) {
        state.consecutiveBashFailures = 0;
        state.consecutiveTargetEdits = 0;
        state.lastFailingTarget = "";
      }
    }
  });
}
