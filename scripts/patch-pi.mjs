#!/usr/bin/env node
// Idempotent, dependency-free, best-effort patches to the bundled pi runtime
// for things little-coder can't express through pi's extension API.
//
// little-coder treats pi as a substrate it owns, not a boundary — but pi is a
// normal npm dependency, so we can't ship a modified copy of it. Instead the
// launcher applies small source edits to the installed pi on every launch by
// calling applyPiPatches().
//
// Launch-time is the only hook there is, by design. little-coder ships NO npm
// install scripts: a `postinstall` was the one thing tripping Socket's AI
// malware scan (issue #75), and it was already redundant — the in-app
// `/update` and the launcher's self-update both install with --ignore-scripts
// (issue #50), so a postinstall never ran for anyone upgrading. Patching from
// the launcher also means we patch wherever pi actually lives, including
// bun's flat global layout, and it self-heals if pi is reinstalled under us.
//
// Contract: NEVER throw. A failed patch must not break a launch — the only
// consequence is the un-patched UI.
//
// Current patches:
//   1. Suppress pi's bare "Operation aborted" assistant-message marker. Harness
//      interventions surface their own single "harness intervention: …" line,
//      and a user ESC is self-evident; the stacked red marker was noise. A
//      genuine custom errorMessage (not the default abort string) is preserved.
//   2. Drain follow-up queue in print mode.
//   3. Suppress prefilling editor with aborted queued text on user interrupt/abort.

import { readFileSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { homedir } from "node:os";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const PI_PKG = "@earendil-works/pi-coding-agent";

const ABORT_MARKER_PATCH = {
  rel: "dist/modes/interactive/components/assistant-message.js",
  // Skip if our edit is already present (idempotency).
  applied: 'little-coder patch: suppress the bare "Operation aborted" marker',
  // Exact original block shipped by pi 0.83.x. If it doesn't match (pi changed),
  // we skip silently rather than guess.
  find:
    '                const abortMessage = message.errorMessage && message.errorMessage !== "Request was aborted"\n' +
    "                    ? message.errorMessage\n" +
    '                    : "Operation aborted";\n' +
    "                this.contentContainer.addChild(new Spacer(1));\n" +
    "                this.contentContainer.addChild(new Text(theme.fg(\"error\", abortMessage), this.outputPad, 0));",
  replace:
    '                // little-coder patch: suppress the bare "Operation aborted" marker.\n' +
    "                // Harness interventions surface their own single\n" +
    '                // "harness intervention: …" line, and a user ESC is self-evident.\n' +
    "                // A genuine custom errorMessage is still shown.\n" +
    '                const abortMessage = message.errorMessage && message.errorMessage !== "Request was aborted"\n' +
    "                    ? message.errorMessage\n" +
    "                    : null;\n" +
    "                if (abortMessage) {\n" +
    "                    this.contentContainer.addChild(new Spacer(1));\n" +
    "                    this.contentContainer.addChild(new Text(theme.fg(\"error\", abortMessage), this.outputPad, 0));\n" +
    "                }",
};

const PRINT_MODE_FOLLOWUP_PATCH = {
  rel: "dist/modes/print-mode.js",
  applied: "little-coder patch: drain follow-up queue in print mode",
  find:
    "        await rebindSession();\n" +
    "        if (initialMessage) {\n" +
    "            await session.prompt(initialMessage, { images: initialImages });\n" +
    "        }\n" +
    "        for (const message of messages) {\n" +
    "            await session.prompt(message);\n" +
    "        }",
  replace:
    "        await rebindSession();\n" +
    "        // little-coder patch: drain follow-up queue in print mode\n" +
    "        if (initialMessage) {\n" +
    "            await session.prompt(initialMessage, { images: initialImages });\n" +
    "        }\n" +
    "        for (const message of messages) {\n" +
    "            await session.prompt(message);\n" +
    "        }\n" +
    "        while (session.pendingMessageCount > 0) {\n" +
    "            const { followUp } = session.clearQueue();\n" +
    "            if (!followUp || followUp.length === 0) break;\n" +
    "            for (const followUpMsg of followUp) {\n" +
    "                await session.prompt(followUpMsg);\n" +
    "            }\n" +
    "        }",
};

const INTERRUPT_EDITOR_CLEAN_PATCH = {
  rel: "dist/modes/interactive/interactive-mode.js",
  applied: "little-coder patch: clean editor on interrupt abort",
  find:
    "    restoreQueuedMessagesToEditor(options) {\n" +
    "        const { steering, followUp } = this.clearAllQueues();\n" +
    "        const allQueued = [...steering, ...followUp];\n" +
    "        if (allQueued.length === 0) {\n" +
    "            this.updatePendingMessagesDisplay();\n" +
    "            if (options?.abort) {\n" +
    "                this.agent.abort();\n" +
    "            }\n" +
    "            return 0;\n" +
    "        }\n" +
    '        const queuedText = allQueued.join("\\n\\n");\n' +
    "        const currentText = options?.currentText ?? this.editor.getText();\n" +
    '        const combinedText = [queuedText, currentText].filter((t) => t.trim()).join("\\n\\n");\n' +
    "        this.editor.setText(combinedText);\n" +
    "        this.updatePendingMessagesDisplay();\n" +
    "        if (options?.abort) {\n" +
    "            this.agent.abort();\n" +
    "        }\n" +
    "        return allQueued.length;\n" +
    "    }",
  replace:
    "    restoreQueuedMessagesToEditor(options) {\n" +
    "        const { steering, followUp } = this.clearAllQueues();\n" +
    "        // little-coder patch: clean editor on interrupt abort\n" +
    "        if (options?.abort) {\n" +
    '            this.editor.setText("");\n' +
    "            this.updatePendingMessagesDisplay();\n" +
    "            this.agent.abort();\n" +
    "            return 0;\n" +
    "        }\n" +
    "        const allQueued = [...steering, ...followUp];\n" +
    "        if (allQueued.length === 0) {\n" +
    "            this.updatePendingMessagesDisplay();\n" +
    "            return 0;\n" +
    "        }\n" +
    '        const queuedText = allQueued.join("\\n\\n");\n' +
    "        const currentText = options?.currentText ?? this.editor.getText();\n" +
    '        const combinedText = [queuedText, currentText].filter((t) => t.trim()).join("\\n\\n");\n' +
    "        this.editor.setText(combinedText);\n" +
    "        this.updatePendingMessagesDisplay();\n" +
    "        return allQueued.length;\n" +
    "    }",
};

// Integrazione da little-coder 1.20.0 (#127): ripara caratteri di controllo non escaped
// (es. newline raw in oldText/newText) quando i modelli locali inviano edits come stringa JSON.
// ── patch 2: edit-tool `edits` JSON repair (issue #127) ─────────────────────
//
// pi already handles a model that sends `edits` as a JSON *string* instead of
// an array. That recovery is a bare `JSON.parse` in a `try`, and it fails on
// the single most common way a small local model writes one: raw, unescaped
// newlines inside the `oldText` / `newText` values, which is what multi-line
// code IS. `JSON.parse` throws "Bad control character in string literal", the
// empty `catch` swallows it, `edits` stays a string, and schema validation
// then refuses the call with `edits.0: must be object`.
//
// The consequence is worse than one failed call. `write` is refused for a file
// that already exists (write-guard, by design), and `edit` cannot be produced,
// so a model that has correctly diagnosed a bug has no way left to deliver the
// patch. brlucasdx measured six of these in a single session.
//
// This cannot be fixed from an extension: pi's agent loop runs
// prepareArguments -> validateToolArguments -> beforeToolCall, so validation
// has already rejected the call before any `tool_call` hook sees it. Patching
// pi's own recovery is the only place the repair can live.

/**
 * Escape raw CR / LF / TAB that appear INSIDE JSON string literals, leaving
 * structural whitespace between tokens untouched.
 *
 * Quote/escape state is tracked so a `"` that is itself escaped (`\"`) does not
 * flip the parser out of the string, which is exactly the case in code being
 * edited. Total and allocation-cheap; a string that needs no repair comes back
 * unchanged and re-parses identically.
 *
 * NOTE: this function is injected into pi's source verbatim via
 * `String(repairJsonControlChars)`, so it must not reference anything outside
 * its own body. The export exists so the unit tests exercise the SAME code that
 * ships, rather than a copy that can drift from it.
 */
export function repairJsonControlChars(text) {
  let out = "";
  let inStr = false;
  let esc = false;
  for (const ch of text) {
    if (esc) {
      out += ch;
      esc = false;
      continue;
    }
    if (ch === "\\") {
      out += ch;
      esc = true;
      continue;
    }
    if (ch === '"') {
      inStr = !inStr;
      out += ch;
      continue;
    }
    if (inStr) {
      if (ch === "\n") {
        out += "\\n";
        continue;
      }
      if (ch === "\r") {
        out += "\\r";
        continue;
      }
      if (ch === "\t") {
        out += "\\t";
        continue;
      }
    }
    out += ch;
  }
  return out;
}

const EDIT_REPAIR_APPLIED = "little-coder patch: repair raw control chars in a JSON-string `edits`";

/** The replacement `catch` body, with the repair function inlined. */
function editRepairCatch(indent) {
  const i = " ".repeat(indent);
  return (
    `catch {\n` +
    `${i}    // ${EDIT_REPAIR_APPLIED} (issue #127).\n` +
    `${i}    // Small local models emit literal newlines inside oldText/newText;\n` +
    `${i}    // JSON.parse rejects those as "Bad control character in string\n` +
    `${i}    // literal", and the original empty catch left \`edits\` a string for\n` +
    `${i}    // schema validation to refuse. With write refused for an existing\n` +
    `${i}    // file, that left the model no way to deliver a patch at all.\n` +
    `${i}    try {\n` +
    `${i}        const repair = ${String(repairJsonControlChars).split("\n").join(`\n${i}        `)};\n` +
    `${i}        const repaired = JSON.parse(repair(args.edits));\n` +
    `${i}        if (Array.isArray(repaired))\n` +
    `${i}            args.edits = repaired;\n` +
    `${i}    }\n` +
    `${i}    catch { }\n` +
    `${i}}`
  );
}

// pi ships two copies of the edit tool: the coding agent's own (used by the
// TUI and by `-p`) and pi-agent-core's harness copy (the path brlucasdx
// quoted). They differ only in formatting, so each gets its own exact `find`.
const EDIT_REPAIR_PATCHES = [
  {
    rel: "dist/core/tools/edit.js",
    applied: EDIT_REPAIR_APPLIED,
    find:
      "            if (Array.isArray(parsed))\n" +
      "                args.edits = parsed;\n" +
      "        }\n" +
      "        catch { }\n" +
      "    }\n" +
      "    const legacy = args;",
    replace:
      "            if (Array.isArray(parsed))\n" +
      "                args.edits = parsed;\n" +
      "        }\n" +
      "        " + editRepairCatch(8) + "\n" +
      "    }\n" +
      "    const legacy = args;",
  },
  {
    rel: "node_modules/@earendil-works/pi-agent-core/dist/harness/tools/edit.js",
    applied: EDIT_REPAIR_APPLIED,
    find:
      "            if (Array.isArray(parsed))\n" +
      "                args.edits = parsed;\n" +
      "        }\n" +
      "        catch { }\n" +
      "    }\n" +
      "    const legacy = args;",
    replace:
      "            if (Array.isArray(parsed))\n" +
      "                args.edits = parsed;\n" +
      "        }\n" +
      "        " + editRepairCatch(8) + "\n" +
      "    }\n" +
      "    const legacy = args;",
  },
];

export const PATCHES = [ABORT_MARKER_PATCH, PRINT_MODE_FOLLOWUP_PATCH, INTERRUPT_EDITOR_CLEAN_PATCH, ...EDIT_REPAIR_PATCHES];

export function resolveAllPiRoots(piRootOverride) {
  const roots = new Set();
  if (piRootOverride && existsSync(join(piRootOverride, "package.json"))) {
    roots.add(resolve(piRootOverride));
  }

  // 1) Module resolution (respects npm hoisting).
  try {
    const require = createRequire(import.meta.url);
    const resolved = dirname(require.resolve(`${PI_PKG}/package.json`));
    if (existsSync(join(resolved, "package.json"))) {
      roots.add(resolve(resolved));
    }
  } catch {
    // pi may not export package.json — fall through.
  }

  // 2) Nested node_modules next to this package root (scripts/ -> ..).
  try {
    const here = dirname(fileURLToPath(import.meta.url));
    const nested = join(here, "..", "node_modules", ...PI_PKG.split("/"));
    if (existsSync(join(nested, "package.json"))) {
      roots.add(resolve(nested));
    }
  } catch {
    // ignore
  }

  // 3) Global NVM installations (~/.nvm/versions/node/*/lib/node_modules/)
  try {
    const home = homedir();
    const nvmNodeDir = join(home, ".nvm", "versions", "node");
    if (existsSync(nvmNodeDir)) {
      const versions = readdirSync(nvmNodeDir);
      for (const ver of versions) {
        const candidate = join(nvmNodeDir, ver, "lib", "node_modules", ...PI_PKG.split("/"));
        if (existsSync(join(candidate, "package.json"))) {
          roots.add(resolve(candidate));
        }
      }
    }
  } catch {
    // ignore
  }

  // 4) System-wide node_modules
  for (const globalDir of ["/usr/local/lib/node_modules", "/usr/lib/node_modules"]) {
    try {
      const candidate = join(globalDir, ...PI_PKG.split("/"));
      if (existsSync(join(candidate, "package.json"))) {
        roots.add(resolve(candidate));
      }
    } catch {
      // ignore
    }
  }

  return Array.from(roots);
}

export function resolvePiRoot(piRootOverride) {
  const roots = resolveAllPiRoots(piRootOverride);
  return roots.length > 0 ? roots[0] : null;
}

/**
 * Apply all pi patches in place. Best-effort and idempotent.
 * @param {string} [piRootOverride] Known pi package root. The launcher passes
 *   its already-resolved path (the layout it actually spawns); when omitted we
 *   fall back to resolving pi ourselves.
 */
export function applyPiPatches(piRootOverride) {
  const piRoots = resolveAllPiRoots(piRootOverride);
  if (piRoots.length === 0) return;
  for (const piRoot of piRoots) {
    for (const p of PATCHES) {
      try {
        const file = join(piRoot, p.rel);
        if (!existsSync(file)) continue;
        const src = readFileSync(file, "utf8");
        if (src.includes(p.applied)) continue; // already patched
        if (!src.includes(p.find)) continue; // pi changed — skip silently
        writeFileSync(file, src.replace(p.find, p.replace));
      } catch {
        // best-effort: never break install or launch
      }
    }
  }
}

try {
  if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
    applyPiPatches();
  }
} catch {
  // ignore
}
