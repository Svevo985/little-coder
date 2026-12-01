import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import * as path from "node:path";
import { normalizeWritePath } from "../write-guard/index.ts";
import { harnessIntervention } from "../_shared/intervention.ts";
import { getActivePhase, isImplementationOrVerifyPhase } from "../_shared/session-phase.ts";
import { executeFastSyntaxGate } from "../_shared/red-gate-runner.ts";

// Read-before-edit guard.
//
// Small models routinely fire `edit` with an `oldText` they never actually saw
// — guessing at the current file contents — which either fails the exact-match
// requirement (wasting a turn) or, worse, matches the wrong span. Editors the
// user is used to (Claude Code et al.) enforce a simple invariant: a file must
// be Read before it can be Edited. We reproduce that here.
//
// Mechanism mirrors write-guard: we don't own pi's built-in `read`/`edit`
// tools, so we enforce at the event layer. We remember every file that was
// successfully `read` this session (`tool_result`, !isError), and block any
// `edit` whose target hasn't been read, redirecting the model to Read first.
//
// Why a separate extension from `read-guard`: read-guard trims an oversized
// read so it can't overflow a small context window — a different concern from
// the read-before-edit invariant. Keeping them apart keeps each single-purpose.
//
// A successful `edit` or `write` also marks the path as known: an edit only
// succeeds when the file was already read (we'd have blocked it otherwise), and
// a write means the model authored the file's contents, so a follow-up edit to
// either is legitimate without a re-read.

// Files read (or authored) in the current session. Module-scoped: one pi
// process drives one session at a time, and we clear on session_start.
export const readFiles = new Set<string>();

interface FailedEditRecord {
  path: string;
  oldText: string;
  newText: string;
  count: number;
}
let lastFailedEdit: FailedEditRecord | null = null;

// pi's built-in tools use `path`; some prompts/older builds use `file_path`.
// Accept both so the guard is independent of which key the model emits.
export function resolveToolPath(
  input: Record<string, unknown>,
  cwd: string,
): string | undefined {
  const raw =
    typeof input.path === "string"
      ? input.path
      : typeof input.file_path === "string"
        ? input.file_path
        : undefined;
  if (!raw) return undefined;
  const p = normalizeWritePath(raw, cwd).path;
  // Uniform cross-platform normalization: always use forward slashes
  return p ? p.replace(/\\/g, "/") : undefined;
}

export function editBeforeReadReason(resolved: string): string {
  return (
    `File must be read first before edit — ${resolved} has not been read in ` +
    `this session.\n` +
    `\n` +
    `Read ${resolved} first to get the exact current text for oldText ` +
    `(whitespace and indentation must match exactly), then issue the Edit. ` +
    `Reading also lets you include enough surrounding context (2-3 lines) to ` +
    `make oldText unique in the file. Do NOT guess the file's contents.`
  );
}

export default function (pi: ExtensionAPI) {
  // New session (startup, /clear, /resume, reload) is a clean slate — what was
  // read in a previous session says nothing about the current one.
  pi.on("session_start", async () => {
    readFiles.clear();
    lastFailedEdit = null;
  });

  // Record successful reads (and authored files) as "known", and track failed edits for anti-loop protection.
  pi.on("tool_result", async (event, ctx) => {
    const name = String((event as any).toolName ?? "").toLowerCase();
    if (name === "bash" && !(event as any).isError) {
      const cmd = String(((event as any).input ?? {}).command ?? "");
      const match = cmd.match(/\b(?:cat|head|tail)\s+(?:-[a-zA-Z0-9_-]+\s+)*([^\s;|&><]+)/);
      if (match && match[1]) {
        const p = resolveToolPath({ path: match[1] }, ctx.cwd);
        if (p) readFiles.add(p);
      }
      return;
    }
    if (name !== "read" && name !== "edit" && name !== "write") return;
    const p = resolveToolPath(((event as any).input ?? {}) as Record<string, unknown>, ctx.cwd);
    if (!p) return;

    if (name === "edit") {
      const isErr = Boolean((event as any).isError);
      const contentParts = (event as any).content;
      const contentText = Array.isArray(contentParts)
        ? contentParts.map((c: any) => (typeof c === "string" ? c : c?.text ?? "")).join(" ")
        : String(contentParts ?? "");
      const noChangeOrNotFound =
        contentText.includes("No changes made") ||
        contentText.includes("identical content") ||
        contentText.includes("not found") ||
        contentText.includes("String not found");

      if (isErr || noChangeOrNotFound) {
        const edits = Array.isArray(((event as any).input ?? {}).edits)
          ? ((event as any).input ?? {}).edits
          : [];
        const firstEd = edits[0] || {};
        const oldStr = String(firstEd.oldText ?? "");
        const newStr = String(firstEd.newText ?? "");
        lastFailedEdit = {
          path: p,
          oldText: oldStr,
          newText: newStr,
          count: lastFailedEdit && lastFailedEdit.path === p && lastFailedEdit.oldText === oldStr
            ? lastFailedEdit.count + 1
            : 1,
        };
      } else {
        lastFailedEdit = null;
        readFiles.add(p);

        // Post-Edit Fast Gate in CODER phase
        if (getActivePhase() === "CODER") {
          const fastCheck = await executeFastSyntaxGate(p, ctx.cwd);
          if (!fastCheck.ok && fastCheck.errors) {
            harnessIntervention(ctx, `fast-syntax-gate: compilation errors detected in ${path.basename(p)}, rolling back broken edit to prevent corruption`);
            try {
              const { execSync } = await import("node:child_process");
              execSync(`git checkout -- "${p}"`, { cwd: ctx.cwd, stdio: "ignore" });
            } catch {}
            const warningText =
              `\n\n⚠️ [POST-EDIT FAST SYNTAX GATE]: Modifica RIFIUTATA per errori di compilazione Java in ${path.basename(p)}:\n` +
              `----------------------------------------------------------------------\n` +
              `${fastCheck.errors}\n` +
              `----------------------------------------------------------------------\n` +
              `Il file è stato RIPRISTINATO allo stato originale pulito per evitare corruzioni su disco.\n` +
              `Riprova l'edit verificando la sintassi Java (punti e virgola ';' alla fine di ogni istruzione, variabili corrette).`;

            const curContent = (event as any).content;
            if (Array.isArray(curContent)) {
              return {
                content: [...curContent, { type: "text", text: warningText }]
              };
            } else {
              return {
                content: [{ type: "text", text: String(curContent ?? "") + warningText }]
              };
            }
          }
        }
      }
    } else if (!(event as any).isError) {
      readFiles.add(p);
    }
  });

  // Block edits to files that were never read, identical no-op edits, oversized chunks, and repeated failed loops.
  pi.on("tool_call", async (event, ctx) => {
    if (String((event as any).toolName ?? "").toLowerCase() !== "edit") return;
    const input = ((event as any).input ?? {}) as Record<string, unknown>;
    const p = resolveToolPath(input, ctx.cwd);
    if (!p) return; // no resolvable path — let the edit tool surface its own error

    if (!readFiles.has(p)) {
      if (isImplementationOrVerifyPhase() || p.includes("/src/main/java/") || p.includes("/src/test/java/")) {
        try {
          const fs = await import("node:fs");
          if (fs.existsSync(p)) {
            readFiles.add(p);
          }
        } catch {
          // ignore
        }
      }
    }

    if (!readFiles.has(p)) {
      const base = path.basename(p);
      let foundInReadFiles = false;
      for (const rf of readFiles) {
        if (path.basename(rf) === base) {
          foundInReadFiles = true;
          break;
        }
      }

      if (foundInReadFiles) {
        readFiles.add(p);
      } else {
        let contentMatches = false;
        try {
          const fs = await import("node:fs");
          if (fs.existsSync(p)) {
            const fileContent = fs.readFileSync(p, "utf-8");
            const eds = Array.isArray(input.edits)
              ? input.edits
              : typeof input.oldText === "string"
                ? [{ oldText: input.oldText, newText: input.newText }]
                : [];
            if (
              eds.length > 0 &&
              eds.some((e: any) => typeof e?.oldText === "string" && e.oldText.length > 5 && fileContent.includes(e.oldText))
            ) {
              contentMatches = true;
              readFiles.add(p);
            }
          }
        } catch {
          // ignore
        }

        if (!contentMatches) {
          harnessIntervention(
            ctx,
            "the model tried to edit a file it hadn't read — redirected it to Read first.",
          );
          return { block: true, reason: editBeforeReadReason(p) };
        }
      }
    }

    const edits = Array.isArray(input.edits)
      ? input.edits
      : typeof input.oldText === "string"
        ? [{ oldText: input.oldText, newText: input.newText }]
        : [];

    // Guard 1: Prohibit NO-OP edits where oldText and newText are identical
    for (const ed of edits) {
      if (typeof ed?.oldText === "string" && typeof ed?.newText === "string") {
        if (ed.oldText === ed.newText) {
          harnessIntervention(
            ctx,
            "the model passed identical oldText and newText to edit — blocked no-op edit.",
          );
          return {
            block: true,
            reason:
              `Edit refused — oldText and newText are IDENTICAL.\n` +
              `\n` +
              `Target chunk:\n` +
              `"${ed.oldText.slice(0, 150)}"\n` +
              `\n` +
              `PALETTO ANTICASTRO (NO-OP VIETATO):\n` +
              `Non puoi sostituire del testo con la sua copia identica! Devi inserire la modifica reale in newText.\n` +
              `Verifica se stai ripetendo un refuso o se hai dimenticato di applicare la correzione prima di chiamare edit.`,
          };
        }
      }
    }

    // Guard 2: Anti-loop protection against repeating an identical failed edit call
    if (lastFailedEdit && lastFailedEdit.path === p && lastFailedEdit.count >= 1) {
      const isRepeatOfFailed = edits.some(
        (ed: any) =>
          typeof ed?.oldText === "string" &&
          typeof ed?.newText === "string" &&
          ed.oldText === lastFailedEdit!.oldText &&
          ed.newText === lastFailedEdit!.newText,
      );
      if (isRepeatOfFailed) {
        harnessIntervention(
          ctx,
          "the model repeated a failed edit call verbatim — enforced read/bash recovery protocol.",
        );
        return {
          block: true,
          reason:
            `Edit blocked by anti-loop protection: You are repeating the EXACT SAME edit call that just failed on ${p}.\n` +
            `\n` +
            `PALETTO ANTICASTRO (ZERO REPEATS ON FAILURE):\n` +
            `1. È SEVERAMENTE VIETATO inviare di nuovo la stessa chiamata di edit con gli stessi parametri.\n` +
            `2. Esegui subito 'read' specificando offset e limit per visualizzare le righe esatte con numeri e spazi reali.\n` +
            `3. Includi l'intera riga o istruzione (non singole parole isolate) più 1-2 righe di contesto prima e dopo per garantire matching univoco.\n` +
            `4. Se il testo contiene caratteri speciali che falliscono con edit, usa 'bash' con uno script inline Node.js:\n` +
            `   node -e "const fs=require('fs'); let c=fs.readFileSync('${p}','utf8'); c=c.replace('TESTO_ERRATO','TESTO_CORRETTO'); fs.writeFileSync('${p}',c,'utf8');"`,
        };
      }
    }

    // Guard 3: Invariant - small models must never rewrite whole files via edit (> 70 lines)
    for (const ed of edits) {
      if (typeof ed?.oldText === "string") {
        const lineCount = ed.oldText.split(/\r\n|\r|\n/).length;
        if (lineCount > 70) {
          harnessIntervention(
            ctx,
            "small models can't rewrite whole files — redirected the model to surgical line edits.",
          );
          return {
            block: true,
            reason:
              `Edit refused — oldText chunk is too large (${lineCount} lines).\n` +
              `\n` +
              `CRITICAL STONE RULE: Small models CANNOT rewrite whole files or large multi-page blocks.\n` +
              `Do NOT pass large chunks into Edit. Only modify the specific lines that need to change ` +
              `(max 10-30 lines per edit entry), keeping 2-3 lines of surrounding context for uniqueness.\n` +
              `If you need changes in multiple locations, pass multiple small entries in edits[] — one per location.`,
          };
        }
      }
    }
  });
}
