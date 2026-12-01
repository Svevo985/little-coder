import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { existsSync } from "node:fs";
import { basename, isAbsolute, join } from "node:path";
import { harnessIntervention } from "../_shared/intervention.ts";
import { SHELL_TOOLS, detectWriteTargets } from "../_shared/shell-write.ts";
import { checkPhaseWritePermission, isImplementationOrVerifyPhase } from "../_shared/session-phase.ts";
import { healPath } from "../aa-path-healer/index.ts";

// Windows reserved device names. Writing to a file whose basename is one of
// these (with or without an extension, any case) targets a DOS device rather
// than a real file on Windows, leaving an undeletable junk file behind — and
// it's essentially always a mistake elsewhere too (the model treating `nul`
// like `/dev/null`; issue #60). We block it on every platform so a POSIX run
// can't author a file that's a landmine the moment the repo is cloned on
// Windows.
const RESERVED_DEVICE_NAMES = new Set([
  "con",
  "prn",
  "aux",
  "nul",
  ...Array.from({ length: 9 }, (_, i) => `com${i + 1}`),
  ...Array.from({ length: 9 }, (_, i) => `lpt${i + 1}`),
]);

/**
 * True when `filePath`'s final segment is a Windows reserved device name.
 * The check is case-insensitive and ignores any extension (`NUL.txt` and
 * `com1.log` are reserved too — Windows resolves them to the device).
 */
export function isReservedDeviceName(filePath: string): boolean {
  const base = basename(filePath).toLowerCase();
  const stem = base.includes(".") ? base.slice(0, base.indexOf(".")) : base;
  return RESERVED_DEVICE_NAMES.has(stem);
}

/**
 * Resolve a write `path` argument to a concrete on-disk path.
 *
 * Two deterministic rewrites:
 *
 * 1. `"/<single-segment>"` (e.g. `/foo.md`) → `<cwd>/<single-segment>`.
 *    Background: the model has been seen to anchor at filesystem root when
 *    given an "Absolute file path" schema and no obvious directory context.
 *    Genuine system-path writes always include at least one intermediate
 *    directory (`/etc/X`, `/tmp/Y/Z`), so a root + bare filename is almost
 *    always a mistake. Rewriting to cwd matches user intent and avoids
 *    accidentally writing to `/`.
 *
 * 2. Bare filename / relative path (no leading slash) → resolved against cwd.
 *
 * Anything else (absolute path with at least one intermediate directory) is
 * left untouched.
 */
export function normalizeWritePath(
  filePath: string,
  cwd: string = process.cwd(),
): { path: string; rewrittenFrom?: string } {
  if (/^\/[^/]+$/.test(filePath)) {
    return { path: join(cwd, filePath.slice(1)), rewrittenFrom: filePath };
  }
  if (!isAbsolute(filePath)) {
    return { path: join(cwd, filePath) };
  }
  return { path: filePath };
}

// Read whichever key carries the destination path. pi's built-in `write` uses
// `path`; older little-coder builds and some prompts use `file_path`. We accept
// both so the guard is independent of which write implementation is in play.
function pathKey(input: Record<string, unknown>): "path" | "file_path" | undefined {
  if (typeof input.path === "string") return "path";
  if (typeof input.file_path === "string") return "file_path";
  return undefined;
}

// Which tools hand a string to a shell (and so can reach the filesystem without
// going anywhere near the `write` tool) lives in _shared/shell-write.ts — one
// list, shared with permission-gate, so the two can never drift apart the way
// they had in issue #70.

function editRecipe(resolved: string): string {
  return (
    `Write refused — ${resolved} already exists.\n` +
    `\n` +
    `CRITICAL STONE RULE: Small models CANNOT rewrite whole files — NEVER attempt to rewrite or replace the entire file!\n` +
    `Write is for creating NEW files only. To change an existing file, use Edit for SURGICAL, TARGETED line edits only (max 10-30 lines per edit):\n` +
    `  {"name": "edit", "input": {"path": "${resolved}", ` +
    `"edits": [{"oldText": "<exact 1-10 lines currently in the file>", ` +
    `"newText": "<replacement text>"}]}}\n` +
    `\n` +
    `If you do not already know the file's current content, Read it first to get the ` +
    `exact text for oldText (whitespace and indentation must match). Include enough ` +
    `surrounding context (2-3 lines) to make oldText unique in the file.\n` +
    `\n` +
    `DO NOT pass the entire file as oldText/newText. For multiple changes, pass multiple small entries in edits[] — one per location. Do NOT ` +
    `retry Write; it will be refused again.`
  );
}

// Port of tools.py::_write's guard. The whitepaper's benchmark result depends
// on Write refusing whole-file rewrites of existing files (fires on ~57% of
// Polyglot exercises). The earlier implementation registered a *custom* `write`
// tool to enforce this — but pi ships its own built-in `write`
// (`core/tools/write.js`, "overwrites if it does") which shadowed the custom
// one, so on current pi the guard never fired and existing files were silently
// rewritten. We now enforce at the `tool_call` event instead, which fires for
// whichever `write` implementation runs and lets us both normalize the path in
// place and block the call before it executes.
/** A refusal, or null when the destination is fine to write. */
export interface WriteVerdict {
  reason: string;
  /** What to surface on the single "harness intervention: …" line. */
  intervention: string;
}

/**
 * Decide whether `resolved` (an already-normalized absolute path) may be
 * written. Shared by the `write` tool and the shell guard so both refuse the
 * same destinations for the same reasons.
 *
 * @param truncates whether the operation replaces existing content. A shell
 *   append (`>>`) doesn't destroy anything, so it isn't the whole-file-rewrite
 *   failure mode this guard exists to prevent; a reserved device name is still
 *   refused either way.
 */
export function writeVerdict(resolved: string, truncates = true): WriteVerdict | null {
  // Reserved Windows device name (nul, con, com1, …): refuse outright. On
  // Windows this would create an undeletable device-named file (issue #60);
  // everywhere it's a near-certain mistake. Check before existsSync — a
  // reserved name should never be written regardless.
  if (isReservedDeviceName(resolved)) {
    return {
      intervention: `blocked a write to the reserved device name "${basename(resolved)}".`,
      reason:
        `Write refused — "${basename(resolved)}" is a reserved Windows device name ` +
        `(CON, PRN, AUX, NUL, COM1-9, LPT1-9). Writing it creates an undeletable ` +
        `junk file on Windows and is almost never intended.\n` +
        `\n` +
        `If you wanted to discard output, don't write a file at all. If you wanted a ` +
        `real file, choose a normal name (e.g. "notes.txt", "output.log").`,
    };
  }

  if (!truncates) return null; // append — nothing is lost
  if (!existsSync(resolved)) return null; // new file — allow it through

  // Iron-clad paletto: Java source files must NEVER be overwritten with whole-file write!
  if (resolved.endsWith(".java")) {
    return {
      intervention: "strictly blocked dangerous whole-file rewrite of Java source file.",
      reason: editRecipe(resolved),
    };
  }

  // Always allow overwriting artifacts, spec packets, blackboard files, etc.
  const base = basename(resolved);
  if (
    process.env.LITTLE_CODER_ALLOW_WRITE_OVERWRITE === "1" ||
    resolved.includes(".little-coder") ||
    resolved.endsWith(".json") ||
    base === "SPEC_PACKET.md" ||
    base === ".SPEC_PACKET.md" ||
    resolved.endsWith(".log")
  ) {
    return null;
  }

  return {
    intervention: "small models can't rewrite whole files — redirected the model to Edit.",
    reason: editRecipe(resolved),
  };
}

// Port of tools.py::_write's guard. The whitepaper's benchmark result depends
// on Write refusing whole-file rewrites of existing files (fires on ~57% of
// Polyglot exercises). The earlier implementation registered a *custom* `write`
// tool to enforce this — but pi ships its own built-in `write`
// (`core/tools/write.js`, "overwrites if it does") which shadowed the custom
// one, so on current pi the guard never fired and existing files were silently
// rewritten. We now enforce at the `tool_call` event instead, which fires for
// whichever `write` implementation runs and lets us both normalize the path in
// place and block the call before it executes.
export default function (pi: ExtensionAPI) {
  pi.on("tool_call", async (event, ctx) => {
    const toolName = String((event as any).toolName ?? "").toLowerCase();
    if (toolName !== "write" && toolName !== "edit") return;
    const input = ((event as any).input ?? {}) as Record<string, unknown>;
    const key = pathKey(input);
    if (!key) return;

    const { path: resolved } = normalizeWritePath(String(input[key]), ctx.cwd);
    input[key] = resolved;

    // Check dynamic phase permissions (TDD Red-Gate & Test-Lock)
    const phaseCheck = checkPhaseWritePermission(resolved);
    if (!phaseCheck.allowed) {
      harnessIntervention(ctx, `phase guard: blocked ${toolName} on ${basename(resolved)}`);
      return { block: true, reason: phaseCheck.reason };
    }

    if (toolName === "edit") {
      // Edit allowed through phase gate (file-existence / read-guard checks handled by read-guard-edit)
      return;
    }

    if (toolName === "write" && isImplementationOrVerifyPhase()) {
      const base = basename(resolved).toLowerCase();
      if (base === "read_file.py" || base.startsWith("read_file") || base === "edit_file.py") {
        harnessIntervention(ctx, `🛑 [HELPER REJECTED]: Bloccata scrittura di helper script ${base}.`);
        return {
          block: true,
          reason: `🛑 [SCRIPT HELPER NON CONSENTITO]:\n` +
                  `Non creare script helper esterni come '${base}' per leggere o modificare file. Usa i tool nativi 'read', 'grep' ed 'edit'.`,
        };
      }
    }

    const verdict = writeVerdict(resolved);
    if (!verdict) return;
    harnessIntervention(ctx, verdict.intervention);
    return { block: true, reason: verdict.reason };
  });

  // Issue #70: the same guarantee, for the shell. `write` being refused pushed
  // models straight to `cat > file << 'EOF'`, which reached the identical bytes
  // through a tool the guard never looked at — rvanswieten hit it 5x in one
  // session (main.py x3, App.jsx, pyproject.toml).
  //
  // In auto/manual permission mode, permission-gate refuses shell writes before
  // this ever runs. In accept-all mode (benchmarks) it doesn't, so this is the
  // layer that keeps the whole-file-rewrite guarantee intact there.
  pi.on("tool_call", async (event, ctx) => {
    if (!SHELL_TOOLS.has(String((event as any).toolName ?? ""))) return;
    const cmd = ((event as any).input ?? {})?.command;
    if (typeof cmd !== "string" || !cmd) return;

    for (const write of detectWriteTargets(cmd)) {
      const { path: resolved } = normalizeWritePath(write.path, ctx.cwd);

      const phaseCheck = checkPhaseWritePermission(resolved);
      if (!phaseCheck.allowed) {
        harnessIntervention(ctx, `phase guard: blocked shell write to ${basename(resolved)}`);
        return { block: true, reason: phaseCheck.reason };
      }

      const verdict = writeVerdict(resolved, write.kind !== "append");
      if (!verdict) continue;
      harnessIntervention(ctx, verdict.intervention);
      return {
        block: true,
        reason:
          `${verdict.reason}\n` +
          `\n` +
          `(This applies to shell redirection too — writing the file with ` +
          `\`${write.kind === "append" ? ">>" : write.kind === "redirect" ? ">" : write.kind}\` ` +
          `is the same write, so it is refused for the same reason.)`,
      };
    }
  });
}
