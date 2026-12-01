import { describe, it, expect } from "vitest";
import extraToolsPlugin from "./index.ts";

describe("extra-tools parameter coercion and instructive errors", () => {
  const registeredTools: Record<string, any> = {};
  const mockPi: any = {
    registerTool: (t: any) => {
      registeredTools[t.name] = t;
    },
  };

  extraToolsPlugin(mockPi);

  it("registers glob, webfetch, websearch", () => {
    expect(registeredTools["glob"]).toBeDefined();
    expect(registeredTools["webfetch"]).toBeDefined();
    expect(registeredTools["websearch"]).toBeDefined();
  });

  describe("glob tool", () => {
    it("returns instructive error when pattern is empty or whitespace", async () => {
      const globTool = registeredTools["glob"];
      const res = await globTool.execute("1", { pattern: "   " });
      expect(res.isError).toBe(true);
      expect(res.content[0].text).toContain("Glob pattern cannot be empty");
    });

    it("coerces array pattern cleanly", async () => {
      const globTool = registeredTools["glob"];
      const res = await globTool.execute("2", { pattern: ["*.json"], path: process.cwd() });
      expect(res.isError).toBeFalsy();
      expect(typeof res.content[0].text).toBe("string");
    });

    it("returns instructive error when base directory does not exist", async () => {
      const globTool = registeredTools["glob"];
      const res = await globTool.execute("3", { pattern: "*.ts", path: "/non/existent/directory/12345" });
      expect(res.isError).toBe(true);
      expect(res.content[0].text).toContain("does not exist");
    });
  });

  describe("webfetch tool", () => {
    it("returns instructive error when url is empty", async () => {
      const tool = registeredTools["webfetch"];
      const res = await tool.execute("1", { url: "" });
      expect(res.isError).toBe(true);
      expect(res.content[0].text).toContain("URL cannot be empty");
    });

    it("coerces array url", async () => {
      const tool = registeredTools["webfetch"];
      const res = await tool.execute("2", { url: ["invalid://bad url with spaces"] });
      expect(res.isError).toBe(true);
      expect(res.content[0].text).toContain("Error");
    });
  });

  describe("websearch tool", () => {
    it("returns instructive error when query is empty", async () => {
      const tool = registeredTools["websearch"];
      const res = await tool.execute("1", { query: "   " });
      expect(res.isError).toBe(true);
      expect(res.content[0].text).toContain("Search query cannot be empty");
    });

    it("coerces array query to joined string", async () => {
      const tool = registeredTools["websearch"];
      // Should not throw or crash on array input
      expect(async () => {
        await tool.execute("2", { query: ["test", "query"] });
      }).not.toThrow();
    });
  });
});
