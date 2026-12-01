import { describe, expect, it, beforeAll, afterAll, beforeEach } from "vitest";
import * as fs from "node:fs";
import * as path from "node:path";
import * as os from "node:os";
import pathHealerExtension, {
  healPath,
  healEditOldText,
  healBashCommand,
  makeRelativePath,
  recentDiscoveredFiles,
  clearPathHealerCache,
  sanitizeRawPath,
  normalizeToken,
  isFuzzyMatch,
} from "./index.ts";

describe("aa-path-healer (Project-Agnostic & Polyglot)", () => {
  let tempProjectDir: string;

  beforeAll(() => {
    tempProjectDir = fs.mkdtempSync(path.join(os.tmpdir(), "path-healer-spec-"));

    // Create realistic mock project structure
    const dirs = [
      "src/main/core/service",
      "src/main/core/repository",
      "src/test/core/service",
      "config",
      "docs/api references",
    ];
    for (const d of dirs) {
      fs.mkdirSync(path.join(tempProjectDir, d), { recursive: true });
    }

    // Populate mock files
    fs.writeFileSync(
      path.join(tempProjectDir, "package.json"),
      JSON.stringify({ name: "mock-project", version: "1.0.0" }, null, 2),
      "utf-8"
    );

    fs.writeFileSync(
      path.join(tempProjectDir, "src/main/core/service/DataProcessor.ts"),
      `export class DataProcessor {\n\tpublic processData(input: string): string {\n\t\treturn input.trim();\n\t}\n}\n`,
      "utf-8"
    );

    fs.writeFileSync(
      path.join(tempProjectDir, "src/main/core/service/BookingSlotManager.ts"),
      `export class BookingSlotManager {\n\tpublic bookSlot(slotId: string): boolean {\n\t\treturn true;\n\t}\n}\n`,
      "utf-8"
    );

    fs.writeFileSync(
      path.join(tempProjectDir, "src/test/core/service/DataWorkflowTests.ts"),
      `import { describe, it, expect } from "vitest";\ndescribe("DataWorkflow", () => {\n  it("works", () => expect(true).toBe(true));\n});\n`,
      "utf-8"
    );

    fs.writeFileSync(
      path.join(tempProjectDir, "src/test/core/service/BookingSlotManagerTests.ts"),
      `import { describe, it, expect } from "vitest";\ndescribe("BookingSlotManagerTests", () => {});\n`,
      "utf-8"
    );

    fs.writeFileSync(
      path.join(tempProjectDir, "docs/api references/guide.md"),
      `# API Guide\nDocumentation details\n`,
      "utf-8"
    );
  });

  afterAll(() => {
    try {
      fs.rmSync(tempProjectDir, { recursive: true, force: true });
    } catch {}
  });

  beforeEach(() => {
    clearPathHealerCache();
  });

  describe("Token Normalization & Fuzzy Helpers", () => {
    it("normalizes spaced and camelCase tokens identically", () => {
      expect(normalizeToken("Data Processor")).toBe("dataprocessor");
      expect(normalizeToken("data-processor")).toBe("dataprocessor");
      expect(normalizeToken("DataProcessor")).toBe("dataprocessor");
      expect(normalizeToken("Booking Slot Manager Tests.ts")).toBe("bookingslotmanagerteststs");
    });

    it("matches fuzzy tokens with small edit distances", () => {
      const res = isFuzzyMatch("DataProcssor.ts", "DataProcessor.ts");
      expect(res.match).toBe(true);
      expect(res.score).toBeGreaterThan(60);
    });

    it("matches normalized tokens across spaces and word splits", () => {
      const res = isFuzzyMatch("Booking Slot Manager", "BookingSlotManager");
      expect(res.match).toBe(true);
      expect(res.score).toBeGreaterThanOrEqual(85);
    });
  });

  describe("sanitizeRawPath", () => {
    it("unwraps quotes and backticks", () => {
      expect(sanitizeRawPath('"src/main/core/service/DataProcessor.ts"')).toBe("src/main/core/service/DataProcessor.ts");
      expect(sanitizeRawPath("'config/app.json'")).toBe("config/app.json");
      expect(sanitizeRawPath("`package.json`")).toBe("package.json");
    });

    it("unescapes backslash spaces and converts backslashes", () => {
      expect(sanitizeRawPath("docs/api\\ references/guide.md")).toBe("docs/api references/guide.md");
      expect(sanitizeRawPath("src\\main\\core\\service\\DataProcessor.ts")).toBe("src/main/core/service/DataProcessor.ts");
    });

    it("unwraps markdown links and strips line numbers/anchors", () => {
      expect(sanitizeRawPath("[DataProcessor](src/main/core/service/DataProcessor.ts)")).toBe(
        "src/main/core/service/DataProcessor.ts"
      );
      expect(sanitizeRawPath("src/main/core/service/DataProcessor.ts:42")).toBe(
        "src/main/core/service/DataProcessor.ts"
      );
      expect(sanitizeRawPath("src/main/core/service/DataProcessor.ts#L10-L20")).toBe(
        "src/main/core/service/DataProcessor.ts"
      );
    });
  });

  describe("healPath", () => {
    it("preserves already valid existing files", () => {
      const validPath = path.join(tempProjectDir, "package.json");
      const res = healPath(validPath, tempProjectDir);
      expect(res.path).toBe(validPath);
    });

    it("resolves relative path in cwd", () => {
      const res = healPath("package.json", tempProjectDir);
      expect(res.path).toBe(path.join(tempProjectDir, "package.json"));
    });

    it("heals lone basename by unique search in cwd (DataProcessor.ts)", () => {
      const res = healPath("DataProcessor.ts", tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(path.join(tempProjectDir, "src/main/core/service/DataProcessor.ts"));
    });

    it("heals fuzzy Levenshtein match on existing file (BookingSltManager.ts -> BookingSlotManager.ts)", () => {
      const typo = "src/main/core/service/BookingSltManager.ts";
      const res = healPath(typo, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(path.join(tempProjectDir, "src/main/core/service/BookingSlotManager.ts"));
    });

    it("heals hallucinated spaced path for read (Data Workflow Tests.ts)", () => {
      const spaced = "src/test/core/service/Data Workflow Tests.ts";
      const res = healPath(spaced, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(path.join(tempProjectDir, "src/test/core/service/DataWorkflowTests.ts"));
    });

    it("heals directory fuzzy match for ls on misspelled directory", () => {
      const misspelledDir = "src/main/core/servce";
      const res = healPath(misspelledDir, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(path.join(tempProjectDir, "src/main/core/service"));
    });

    it("heals directory with hallucinated spaces and casing (Core / Service)", () => {
      const spacedDir = "src/Main/Core / Service";
      const res = healPath(spacedDir, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(path.join(tempProjectDir, "src/main/core/service"));
    });

    it("heals path from recentDiscoveredFiles", () => {
      const discovered = path.join(tempProjectDir, "src/test/core/service/CustomDiscoveredFile.ts");
      recentDiscoveredFiles.add(discovered);
      const res = healPath("CustomDiscoveredFile.ts", tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(discovered);
    });

    it("heals absolute path with mangled cwd prefix", () => {
      const baseDirName = path.basename(tempProjectDir);
      const mangledDir = path.join(path.dirname(tempProjectDir), `${baseDirName} 2026`);
      const res = healPath(mangledDir, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.path).toBe(tempProjectDir);
    });
  });

  describe("healEditOldText", () => {
    it("heals indentation/tab mismatch when trimmed lines match uniquely", () => {
      const targetFile = path.join(tempProjectDir, "src/main/core/service/DataProcessor.ts");
      const spaceIndented = "  public processData(input: string): string {\n    return input.trim();\n  }";
      const res = healEditOldText(targetFile, spaceIndented, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.oldText).toContain("\tpublic processData(input: string): string");
    });

    it("leaves exact match untouched", () => {
      const targetFile = path.join(tempProjectDir, "src/main/core/service/DataProcessor.ts");
      const exact = "\tpublic processData(input: string): string {\n\t\treturn input.trim();\n\t}";
      const res = healEditOldText(targetFile, exact, tempProjectDir);
      expect(res.healed).toBe(false);
      expect(res.oldText).toBe(exact);
    });
  });

  describe("healBashCommand", () => {
    it("replaces unquoted mangled path with relative path", () => {
      const cmd = `cat ${tempProjectDir}/package.json`;
      const res = healBashCommand(cmd, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.command).toBe("cat ./package.json");
    });

    it("heals quoted paths with spaces in bash commands", () => {
      const cmd = `cat "${tempProjectDir}/docs/api references/guide.md"`;
      const res = healBashCommand(cmd, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.command).toBe('cat "./docs/api references/guide.md"');
    });

    it("heals ls commands with misspelled directories", () => {
      const cmd = "ls src/main/core/servce";
      const res = healBashCommand(cmd, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.command).toBe("ls ./src/main/core/service");
    });

    it("strips redundant binary absolute prefixes (e.g. /bin/cat -> cat)", () => {
      const cmd = "/bin/cat ./package.json";
      const res = healBashCommand(cmd, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.command).toBe("cat ./package.json");
    });

    it("rewrites bash builtin read command into cat", () => {
      const cmd = "read ./package.json";
      const res = healBashCommand(cmd, tempProjectDir);
      expect(res.healed).toBe(true);
      expect(res.command).toBe("cat ./package.json");
    });
  });

  describe("makeRelativePath", () => {
    it("converts exact cwd to .", () => {
      expect(makeRelativePath(tempProjectDir, tempProjectDir)).toBe(".");
      expect(makeRelativePath(tempProjectDir + "/", tempProjectDir)).toBe(".");
    });

    it("converts absolute path inside cwd to relative path", () => {
      const abs = path.join(tempProjectDir, "package.json");
      const rel = makeRelativePath(abs, tempProjectDir);
      expect(rel).toBe("./package.json");
    });
  });

  describe("Tool Interception across ALL file/directory tools", () => {
    function createMockPi() {
      const handlers: Record<string, Function[]> = {};
      return {
        on: (event: string, handler: Function) => {
          handlers[event] = handlers[event] || [];
          handlers[event].push(handler);
        },
        emitToolCall: async (toolName: string, input: any, cwd: string) => {
          const list = handlers["tool_call"] || [];
          const mockCtx = {
            cwd,
            ui: {
              notify: () => {},
            },
          };
          for (const fn of list) {
            await fn({ toolName, input }, mockCtx);
          }
        },
        emitToolResult: async (toolName: string, content: any, cwd: string) => {
          const list = handlers["tool_result"] || [];
          const mockCtx = {
            cwd,
            ui: {
              notify: () => {},
            },
          };
          for (const fn of list) {
            await fn({ toolName, content }, mockCtx);
          }
        },
      };
    }

    it("intercepts ls with misspelled directory", async () => {
      const pi = createMockPi();
      pathHealerExtension(pi as any);

      const input = { path: "src/main/core/servce" };
      await pi.emitToolCall("ls", input, tempProjectDir);
      expect(input.path).toBe("./src/main/core/service");
    });

    it("intercepts read with hallucinated spaced path", async () => {
      const pi = createMockPi();
      pathHealerExtension(pi as any);

      const input = { path: "src/test/core/service/Data Workflow Tests.ts" };
      await pi.emitToolCall("read", input, tempProjectDir);
      expect(input.path).toBe("./src/test/core/service/DataWorkflowTests.ts");
    });

    it("intercepts write, edit, grep, find, and glob", async () => {
      const pi = createMockPi();
      pathHealerExtension(pi as any);

      const toolsAndInputs = [
        { name: "write", input: { path: "src/main/core/servce/NewFile.ts" } },
        { name: "edit", input: { path: "DataProcessor.ts" } },
        { name: "grep", input: { path: "src/main/core/servce" } },
        { name: "find", input: { path: "src/main/core/servce" } },
        { name: "glob", input: { path: "src/main/core/servce" } },
      ];

      for (const t of toolsAndInputs) {
        await pi.emitToolCall(t.name, t.input, tempProjectDir);
        expect(t.input.path).toMatch(/\.\/src\/main\/core\/service/);
      }
    });

    it("registers files discovered by ls into recentDiscoveredFiles", async () => {
      const pi = createMockPi();
      pathHealerExtension(pi as any);

      await pi.emitToolResult(
        "ls",
        [{ type: "text", text: "package.json\nsrc/\n" }],
        tempProjectDir
      );

      expect(recentDiscoveredFiles.has(path.join(tempProjectDir, "package.json"))).toBe(true);
    });
  });
});
