import { describe, it, expect } from "vitest";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  loadMergedMcpConfig,
  jsonSchemaToTypebox,
  sanitizeToolName,
  shouldAutoStartServer,
} from "./index.ts";

describe("mcp-bridge", () => {
  it("merges global and project mcp.json configs with project precedence", () => {
    const root = mkdtempSync(join(tmpdir(), "lc-mcp-"));
    try {
      const home = join(root, "home");
      const cwd = join(root, "proj");
      mkdirSync(join(home, ".pi", "agent"), { recursive: true });
      mkdirSync(join(cwd, ".pi"), { recursive: true });

      writeFileSync(
        join(home, ".pi", "agent", "mcp.json"),
        JSON.stringify({
          settings: { toolPrefix: "mcp", requestTimeoutMs: 30000 },
          mcpServers: {
            codegraph: { command: "codegraph", args: ["serve", "--mcp"], lifecycle: "eager" },
            playwright: { command: "pw", lifecycle: "eager" },
          },
        }),
      );
      writeFileSync(
        join(cwd, ".pi", "mcp.json"),
        JSON.stringify({
          mcpServers: {
            custom: { command: "node", args: ["srv.js"], lifecycle: "eager" },
          },
        }),
      );

      const merged = loadMergedMcpConfig(cwd, home);
      expect(merged.toolPrefix).toBe("mcp");
      expect(merged.servers.codegraph?.command).toBe("codegraph");
      expect(merged.servers.custom?.command).toBe("node");
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it("skips duplicate playwright-mcp by default and codegraph when .codegraph/ is absent", () => {
    const root = mkdtempSync(join(tmpdir(), "lc-mcp-decide-"));
    try {
      expect(shouldAutoStartServer("playwright", { command: "pw", lifecycle: "eager" }, root, {}).start).toBe(false);
      expect(
        shouldAutoStartServer("playwright", { command: "pw", lifecycle: "eager" }, root, {
          LITTLE_CODER_ENABLE_PLAYWRIGHT_MCP: "1",
        }).start,
      ).toBe(true);

      expect(shouldAutoStartServer("codegraph", { command: "cg", lifecycle: "eager" }, root, {}).start).toBe(false);
      mkdirSync(join(root, ".codegraph"));
      expect(shouldAutoStartServer("codegraph", { command: "cg", lifecycle: "eager" }, root, {}).start).toBe(true);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it("sanitizes MCP tool names and converts JSON Schema to TypeBox", () => {
    expect(sanitizeToolName("mcp", "desktop-coworker", "mouse_click")).toBe("mcp_desktop_coworker_mouse_click");
    const tb = jsonSchemaToTypebox({
      type: "object",
      properties: {
        query: { type: "string", description: "Query" },
        limit: { type: "integer" },
      },
      required: ["query"],
    }) as any;
    expect(tb.type).toBe("object");
    expect(tb.required).toEqual(["query"]);
    expect(tb.properties.query.type).toBe("string");
  });
});
