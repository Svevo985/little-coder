import { describe, it, expect } from "vitest";
import {
  SUBAGENT_PROFILE_MATRIX,
  ROLE_PERMISSION_MATRIX,
  getProfileAllowedTools,
  getRoleAllowedTools,
  isTestPath,
  isBlackboardOrMetaPath,
  isPathPermittedForRole,
} from "./permission-matrix.ts";

describe("Least-Privilege Permission Matrix", () => {
  describe("SUBAGENT_PROFILE_MATRIX", () => {
    it("defines least-privilege tool sets for all 6 subagent profiles", () => {
      const profiles = ["explorer", "investigator", "analyst", "security", "doc", "general"] as const;
      for (const p of profiles) {
        const tools = SUBAGENT_PROFILE_MATRIX[p];
        expect(tools).toBeDefined();
        expect(tools.length).toBeGreaterThan(0);
        // Nessun subagent deve MAI avere permessi di scrittura, edit o dispatch ricorsivo
        expect(tools).not.toContain("edit");
        expect(tools).not.toContain("write");
        expect(tools).not.toContain("dispatch");
      }
    });

    it("restricts explorer to architecture & blast radius inspection", () => {
      const tools = getProfileAllowedTools("explorer");
      expect(tools).toContain("CodeGraphBlastRadius");
      expect(tools).toContain("SearchKbRag");
      expect(tools).toContain("read");
      expect(tools).not.toContain("bash");
    });

    it("restricts investigator to symbol lookup and browsing", () => {
      const tools = getProfileAllowedTools("investigator");
      expect(tools).toContain("LspFindSymbolAndRefs");
      expect(tools).toContain("BrowserNavigate");
      expect(tools).toContain("read");
      expect(tools).not.toContain("edit");
    });

    it("restricts security profile to read-only search without network or bash", () => {
      const tools = getProfileAllowedTools("security");
      expect(tools).toEqual(["read", "find", "grep", "glob"]);
    });

    it("falls back to general profile for unknown names", () => {
      const tools = getProfileAllowedTools("unknown_profile");
      expect(tools).toEqual(SUBAGENT_PROFILE_MATRIX.general);
    });
  });

  describe("ROLE_PERMISSION_MATRIX", () => {
    it("restricts Planner to test-only writing and prohibits app source mutation", () => {
      const planner = ROLE_PERMISSION_MATRIX.PLANNER;
      expect(planner.writePermission).toBe("test_only");
      expect(planner.allowedTools).toContain("CommitPlannerSpecAndRedGate");
      expect(planner.allowedTools).not.toContain("edit");
    });

    it("restricts Coder to app mutation while forbidding test tampering", () => {
      const coder = ROLE_PERMISSION_MATRIX.CODER;
      expect(coder.writePermission).toBe("app_only");
      expect(coder.allowedTools).toContain("edit");
      expect(coder.allowedTools).toContain("LspReplaceSymbol");
    });

    it("restricts Critic and Tester to read-only execution", () => {
      expect(ROLE_PERMISSION_MATRIX.CRITIC.writePermission).toBe("none");
      expect(ROLE_PERMISSION_MATRIX.TESTER.writePermission).toBe("none");
    });
  });

  describe("Path & Write Permissions Guard", () => {
    it("identifies test and blackboard paths correctly", () => {
      expect(isTestPath("src/test/java/AppTest.java")).toBe(true);
      expect(isTestPath("frontend/src/app.spec.ts")).toBe(true);
      expect(isTestPath("e2e/test_flow.py")).toBe(true);
      expect(isTestPath("src/main/java/App.java")).toBe(false);

      expect(isBlackboardOrMetaPath(".little-coder/blackboard/spec.md")).toBe(true);
      expect(isBlackboardOrMetaPath("README.md")).toBe(true);
      expect(isBlackboardOrMetaPath("src/main/Service.java")).toBe(false);
    });

    it("allows Planner to write to tests and blackboard artifacts", () => {
      const resTest = isPathPermittedForRole("PLANNER", "src/test/java/Test.java", true);
      expect(resTest.permitted).toBe(true);

      const resMeta = isPathPermittedForRole("PLANNER", ".little-coder/spec.md", true);
      expect(resMeta.permitted).toBe(true);
    });

    it("blocks Planner from modifying application sources", () => {
      const res = isPathPermittedForRole("PLANNER", "src/main/java/Service.java", true);
      expect(res.permitted).toBe(false);
      expect(res.reason).toContain("PLANNER GUARD");
    });

    it("blocks Coder from modifying locked test files (Red-Gate invariant)", () => {
      const locked = ["src/test/java/AuthTest.java"];
      const res = isPathPermittedForRole("CODER", "src/test/java/AuthTest.java", true, locked);
      expect(res.permitted).toBe(false);
      expect(res.reason).toContain("RED-GATE GUARD");
    });

    it("allows Coder to edit application source files", () => {
      const locked = ["src/test/java/AuthTest.java"];
      const res = isPathPermittedForRole("CODER", "src/main/java/AuthService.java", true, locked);
      expect(res.permitted).toBe(true);
    });

    it("blocks Critic from writing to any file", () => {
      const res = isPathPermittedForRole("CRITIC", "src/main/java/Any.java", true);
      expect(res.permitted).toBe(false);
      expect(res.reason).toContain("CRITIC GUARD");
    });
  });
});
