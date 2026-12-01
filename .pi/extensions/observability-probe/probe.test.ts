import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { classifyToolError, diagnoseStuckPoint, getLogPaths, safeAppend } from "./index.ts";
import { existsSync, readFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";

describe("Observability Probe - Sonda Tool KO e Troppi Turni", () => {
  const testDir = join(tmpdir(), "lc-test-probe-" + Date.now());

  afterEach(() => {
    try {
      if (existsSync(testDir)) rmSync(testDir, { recursive: true, force: true });
    } catch {
      // Ignora
    }
  });

  describe("classifyToolError (Classificazione Diagnostica Errori Tool)", () => {
    it("rileva violazione di sovrascrittura con write su file esistente", () => {
      const res = classifyToolError("write", { path: "/app/main.py" }, "Write refused — /app/main.py already exists.");
      expect(res.category).toBe("WRITE_ON_EXISTING_FILE");
      expect(res.recommendation).toContain("edit");
    });

    it("rileva errore String not found su edit", () => {
      const res = classifyToolError("edit", { path: "/app/service.java" }, "Error: String not found in target file");
      expect(res.category).toBe("EDIT_STRING_NOT_FOUND");
      expect(res.recommendation).toContain("read");
    });

    it("rileva edit no-op a contenuto identico", () => {
      const res = classifyToolError("edit", { path: "/app/service.java" }, "No changes made: identical content");
      expect(res.category).toBe("EDIT_NOOP_IDENTICAL_CONTENT");
      expect(res.recommendation).toContain("oldText !== newText");
    });

    it("rileva errore python3 su host Windows", () => {
      const res = classifyToolError("bash", { command: "python3 test.py" }, "bash: python3: command not found (exit code 127)");
      expect(res.category).toBe("WINDOWS_PYTHON3_NOT_FOUND");
      expect(res.recommendation).toContain("python");
    });

    it("rileva comandi bloccati da permission-gate whitelist", () => {
      const res = classifyToolError("bash", { command: "nmap 192.168.1.1" }, "Command is not in SAFE_PREFIXES whitelist");
      expect(res.category).toBe("SHELL_PERMISSION_GATED");
    });

    it("rileva blocco di redirezione shell su file", () => {
      const res = classifyToolError("bash", { command: "sed ... > /tmp/check.js" }, 'shell whitelist: this command writes to "/tmp/check.js" via shell redirection. Use the Write tool for a new file, or Edit for an existing one — do not redirect into files.');
      expect(res.category).toBe("SHELL_REDIRECTION_BLOCKED");
      expect(res.recommendation).toContain("write");
    });

    it("rileva blocco di interprete inline node -e", () => {
      const res = classifyToolError("bash", { command: "node -e 'console.log(1)'" }, 'shell whitelist: "node -e" runs code written on the command line, which is not what "node" is on the whitelist for. Running a SCRIPT is (node script.py).');
      expect(res.category).toBe("SHELL_INLINE_INTERPRETER_BLOCKED");
      expect(res.recommendation).toContain("node script.mjs");
    });

    it("rileva errore di process substitution pipe in node", () => {
      const res = classifyToolError("bash", { command: "node --check <(cat a.js)" }, "ENOENT: no such file or directory, open '/proc/818530/fd/pipe:[3698669]'");
      expect(res.category).toBe("SHELL_PROCESS_SUBSTITUTION_BROKEN");
      expect(res.recommendation).toContain("write");
    });

    it("rileva errore di cd con percorso non quotato contenente spazi", () => {
      const res = classifyToolError("bash", { command: "cd /home/user/TEST WORKSPACE/app" }, "/bin/bash: riga 1: cd: troppi argomenti");
      expect(res.category).toBe("UNQUOTED_PATH_WITH_SPACES");
      expect(res.recommendation).toContain("doppi apici");
    });

    it("rileva tentativo vietato di patchare file sorgente con script python", () => {
      const res = classifyToolError("bash", { command: "python3 /tmp/fix_bug.py" }, "AssertionError: old not found");
      expect(res.category).toBe("SCRIPT_PATCHING_FORBIDDEN");
      expect(res.recommendation).toContain("edit");
    });

    it("rileva allucinazione di tool sconosciuto", () => {
      const res = classifyToolError("create_file_tool", {}, "Unknown tool: create_file_tool is not recognized");
      expect(res.category).toBe("UNKNOWN_TOOL_HALLUCINATION");
    });
  });

  describe("diagnoseStuckPoint (Diagnosi Rimpalli e Troppi Turni)", () => {
    it("diagnostica un loop di edit ripetuti", () => {
      const timeline = [
        { turn: 1, timestamp: "T1", tool_calls: [{ name: "read", args: {}, is_error: false }] },
        { turn: 2, timestamp: "T2", tool_calls: [{ name: "edit", args: { path: "A.java" }, is_error: true }] },
        { turn: 3, timestamp: "T3", tool_calls: [{ name: "edit", args: { path: "A.java" }, is_error: true }] },
      ];
      const res = diagnoseStuckPoint("Fix bug in A.java", timeline);
      expect(res.diagnosis).toContain("Loop di modifica concentrato su 'edit'");
      expect(res.recommendation).toContain("read");
    });

    it("diagnostica over-deliberation con troppe letture senza modifiche", () => {
      const timeline = [
        { turn: 1, timestamp: "T1", tool_calls: [{ name: "read", args: {}, is_error: false }] },
        { turn: 2, timestamp: "T2", tool_calls: [{ name: "read", args: {}, is_error: false }] },
        { turn: 3, timestamp: "T3", tool_calls: [{ name: "read", args: {}, is_error: false }] },
        { turn: 4, timestamp: "T4", tool_calls: [{ name: "read", args: {}, is_error: false }] },
      ];
      const res = diagnoseStuckPoint("Explore repository", timeline);
      expect(res.diagnosis).toContain("Over-deliberation");
      expect(res.recommendation).toContain("/planner");
    });
  });

  describe("safeAppend e getLogPaths", () => {
    it("crea la cartella logs e scrive in append", () => {
      const paths = getLogPaths(testDir);
      expect(paths.toolFailuresJsonl).toContain("tool_failures.jsonl");

      safeAppend(paths.toolFailuresJsonl, JSON.stringify({ test: "ok" }) + "\n");
      expect(existsSync(paths.toolFailuresJsonl)).toBe(true);
      const content = readFileSync(paths.toolFailuresJsonl, "utf-8");
      expect(content).toContain('"test":"ok"');
    });
  });
});
