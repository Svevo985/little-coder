import { describe, it, expect, beforeEach, afterEach } from "vitest";
import toolGatingPlugin, { getExplicitAllowedTools, findAliasSuggestion } from "./index.ts";

describe("tool-gating", () => {
  const origEnv = process.env.LITTLE_CODER_ALLOWED_TOOLS;
  const origRoleGating = process.env.LITTLE_CODER_ROLE_GATING;

  afterEach(() => {
    if (origEnv !== undefined) process.env.LITTLE_CODER_ALLOWED_TOOLS = origEnv;
    else delete process.env.LITTLE_CODER_ALLOWED_TOOLS;

    if (origRoleGating !== undefined) process.env.LITTLE_CODER_ROLE_GATING = origRoleGating;
    else delete process.env.LITTLE_CODER_ROLE_GATING;
  });

  describe("getExplicitAllowedTools", () => {
    it("returns null when env var is not set", () => {
      delete process.env.LITTLE_CODER_ALLOWED_TOOLS;
      expect(getExplicitAllowedTools()).toBeNull();
    });

    it("parses comma-separated tool names and trims whitespace", () => {
      process.env.LITTLE_CODER_ALLOWED_TOOLS = "read, write, edit, bash";
      const tools = getExplicitAllowedTools();
      expect(tools).not.toBeNull();
      expect(tools?.has("read")).toBe(true);
      expect(tools?.has("write")).toBe(true);
      expect(tools?.has("edit")).toBe(true);
      expect(tools?.has("bash")).toBe(true);
      expect(tools?.has("other")).toBe(false);
    });
  });

  describe("findAliasSuggestion", () => {
    const allowed = new Set(["read", "write", "edit", "bash", "glob", "ls", "grep"]);

    it("suggests 'read' for 'read_file' or 'cat'", () => {
      expect(findAliasSuggestion("read_file", allowed)).toBe("read");
      expect(findAliasSuggestion("readFile", allowed)).toBe("read");
      expect(findAliasSuggestion("cat", allowed)).toBe("read");
    });

    it("suggests 'bash' for 'run_command' or 'terminal' or 'shell'", () => {
      expect(findAliasSuggestion("run_command", allowed)).toBe("bash");
      expect(findAliasSuggestion("terminal", allowed)).toBe("bash");
      expect(findAliasSuggestion("shell", allowed)).toBe("bash");
    });

    it("matches case-insensitively", () => {
      expect(findAliasSuggestion("READ", allowed)).toBe("read");
      expect(findAliasSuggestion("Glob", allowed)).toBe("glob");
    });

    it("returns null for completely unrelated tool names", () => {
      expect(findAliasSuggestion("launch_rocket", allowed)).toBeNull();
    });
  });

  describe("tool_call hook execution", () => {
    it("blocks unauthorized tools and provides instructive alias suggestions", async () => {
      process.env.LITTLE_CODER_ALLOWED_TOOLS = "read, write, bash";
      const listeners: Record<string, Function> = {};
      const mockPi: any = {
        on: (event: string, handler: Function) => {
          listeners[event] = handler;
        },
      };

      toolGatingPlugin(mockPi);
      expect(listeners["tool_call"]).toBeDefined();

      const blockRes = await listeners["tool_call"]({ toolName: "read_file" });
      expect(blockRes).toBeDefined();
      expect(blockRes.block).toBe(true);
      expect(blockRes.reason).toContain("Did you mean 'read'?");

      const allowRes = await listeners["tool_call"]({ toolName: "read" });
      expect(allowRes).toBeUndefined();
    });
  });
});
