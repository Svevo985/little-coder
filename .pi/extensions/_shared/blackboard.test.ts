import { describe, expect, it } from "vitest";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import {
  initBlackboardRun,
  buildDeveloperHandoffPrompt,
  saveBlackboardArtifact,
  ARTIFACT_NAMES,
} from "./blackboard.ts";

describe("blackboard", () => {
  it("buildDeveloperHandoffPrompt works with empty run and summary", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "bb-test-"));
    const run = initBlackboardRun(tmp);
    const prompt = buildDeveloperHandoffPrompt(run, "Planner found 2 bugs");
    expect(prompt).toContain("Handoff Planner -> Developer");
    expect(prompt).toContain("Planner found 2 bugs");
    expect(prompt).toContain("Piano di Esecuzione");
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("buildDeveloperHandoffPrompt handles partial spec object without architecturalMap", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "bb-test-"));
    const run = initBlackboardRun(tmp);
    saveBlackboardArtifact(run, ARTIFACT_NAMES.SPEC_PACKET, {
      taskId: run.taskId,
      timestamp: new Date().toISOString(),
      verifiedExistingSymbols: ["MyClass.myMethod()"],
    });
    const prompt = buildDeveloperHandoffPrompt(run);
    expect(prompt).toContain("Handoff Planner -> Developer");
    expect(prompt).toContain("MyClass.myMethod()");
    fs.rmSync(tmp, { recursive: true, force: true });
  });
});
