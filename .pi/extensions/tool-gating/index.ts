import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { getActivePhase } from "../_shared/session-phase.ts";
import { getAllowedToolsForPhase } from "../role-arsenal/arsenal-registry.ts";

// Enforces both:
// 1. Explicit LITTLE_CODER_ALLOWED_TOOLS (used by headless sub-coders)
// 2. Dynamic Role-Based Arsenal Gating (Planner vs Developer/Tester/Critic)
//    so models never see or invoke tools belonging to another role.
// 3. Helpful parameter coercion and suggestions for common tool aliases.

const COMMON_TOOL_ALIASES: Record<string, string> = {
  read_file: "read",
  readfile: "read",
  cat: "read",
  write_file: "write",
  writefile: "write",
  create_file: "write",
  edit_file: "edit",
  editfile: "edit",
  replace_file_content: "edit",
  run_command: "bash",
  execute_command: "bash",
  execute_shell: "bash",
  shell: "bash",
  cmd: "bash",
  terminal: "bash",
  sh: "bash",
  find_files: "find",
  file_search: "find",
  list_dir: "ls",
  list_files: "ls",
  dir: "ls",
  search_code: "grep",
  code_search: "grep",
};

export function getExplicitAllowedTools(): Set<string> | null {
  const env = process.env.LITTLE_CODER_ALLOWED_TOOLS;
  if (!env) return null;
  const names = env
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  return names.length === 0 ? null : new Set(names);
}

export function findAliasSuggestion(name: string, allowedSet: Set<string>): string | null {
  const lower = name.toLowerCase().replace(/[-_\s]+/g, "_");
  const suggested = COMMON_TOOL_ALIASES[lower] || COMMON_TOOL_ALIASES[lower.replace(/_/g, "")];
  if (suggested && allowedSet.has(suggested)) {
    return suggested;
  }
  // Case-insensitive match against allowed tools
  for (const allowed of allowedSet) {
    if (allowed.toLowerCase() === lower) {
      return allowed;
    }
  }
  return null;
}

export default function (pi: ExtensionAPI) {
  pi.on("before_agent_start", async (event) => {
    const explicit = getExplicitAllowedTools();
    const roleAllowed =
      process.env.LITTLE_CODER_ROLE_GATING === "0"
        ? null
        : getAllowedToolsForPhase(getActivePhase());

    const effective = explicit || roleAllowed;
    if (!effective) return;

    const opts: any = (event as any).systemPromptOptions ?? {};
    if (!opts.littleCoder) opts.littleCoder = {};
    opts.littleCoder.allowedTools = Array.from(effective);
  });

  pi.on("tool_call", async (event) => {
    const rawName = (event as any).toolName;
    if (typeof rawName !== "string") return;
    const name = rawName.trim();

    const explicit = getExplicitAllowedTools();
    if (explicit && !explicit.has(name)) {
      const suggestion = findAliasSuggestion(name, explicit);
      const hint = suggestion
        ? `\nDid you mean '${suggestion}'? The registered tool name in this environment is '${suggestion}'.`
        : "";
      return {
        block: true,
        reason: `tool '${name}' is not in _allowed_tools [${Array.from(explicit).join(", ")}]${hint}`,
      };
    }

    if (!explicit && process.env.LITTLE_CODER_ROLE_GATING !== "0") {
      // Allow dynamically registered MCP / Pi browser tools unless explicitly restricted
      if (name.startsWith("mcp_") || name === "browser" || name.startsWith("browser_")) {
        return;
      }
      const phase = getActivePhase();
      const roleAllowed = getAllowedToolsForPhase(phase);
      if (!roleAllowed.has(name)) {
        const suggestion = findAliasSuggestion(name, roleAllowed);
        const hint = suggestion
          ? `\n💡 Suggerimento: intendevi '${suggestion}'? In questo ambiente usa '${suggestion}'.`
          : "";
        return {
          block: true,
          reason:
            `🛑 [ROLE ARSENAL GATE]: Il tool '${name}' non appartiene alla rastrelliera della fase attiva (${phase}).${hint}\n` +
            `Tool ammessi in questa fase: [${Array.from(roleAllowed).join(", ")}].`,
        };
      }
    }
  });
}
