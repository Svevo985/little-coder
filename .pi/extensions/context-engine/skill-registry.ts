// skill-registry.ts - Registro e Selezione delle Skill Card per Tool

import { readdirSync, readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseSkillFile } from "../skill-inject/frontmatter.ts";

export interface ToolSkill {
  targetTool: string;
  body: string;
  tokenCost: number;
}

const INTENT_MAP: Record<string, string[]> = {
  read: ["read"], show: ["read"], view: ["read"], cat: ["read"],
  write: ["write"], create: ["write", "bash"],
  implement: ["write", "read"], code: ["write", "read"],
  function: ["write", "edit"], class: ["write", "edit"],
  edit: ["edit"], change: ["edit"], modify: ["edit"],
  fix: ["edit"], update: ["edit"], replace: ["edit"],
  add: ["edit", "write"], refactor: ["edit", "read"],
  run: ["bash"], execute: ["bash"],
  install: ["ShellStart", "bash"], build: ["ShellStart", "bash"],
  test: ["bash"],
  find: ["glob", "grep"], search: ["grep"],
  grep: ["grep"], glob: ["glob"],
  fetch: ["webfetch"], download: ["webfetch"],
  web: ["websearch"],
  research: ["BrowserNavigate", "BrowserExtract", "EvidenceAdd"],
  navigate: ["BrowserNavigate"], browse: ["BrowserNavigate", "BrowserExtract"],
  click: ["BrowserClick"],
  delegate: ["dispatch"], dispatch: ["dispatch"], subagent: ["dispatch"],
};

export class SkillRegistry {
  private skills: Map<string, ToolSkill> = new Map();
  private loaded: boolean = false;
  private pinnedSkill: string | null = null;

  constructor() {
    this.loadSkills();
  }

  private skillsDir(): string {
    const here = dirname(fileURLToPath(import.meta.url));
    return join(here, "..", "..", "..", "skills", "tools");
  }

  public loadSkills(): void {
    if (this.loaded) return;
    this.loaded = true;
    const dir = this.skillsDir();
    if (!existsSync(dir)) return;

    for (const file of readdirSync(dir)) {
      if (!file.endsWith(".md")) continue;
      try {
        const parsed = parseSkillFile(readFileSync(join(dir, file), "utf-8"));
        if (!parsed) continue;
        const target = parsed.frontmatter.target_tool;
        if (typeof target !== "string" || !target) continue;
        const cost = typeof parsed.frontmatter.token_cost === "number" ? parsed.frontmatter.token_cost : 150;
        this.skills.set(target.toLowerCase(), { targetTool: target, body: parsed.body, tokenCost: cost });
      } catch {
        // ignore single parse failure
      }
    }
  }

  public lookup(name: string): ToolSkill | undefined {
    return this.skills.get(name.toLowerCase());
  }

  public pinSkill(toolName: string): boolean {
    const s = this.lookup(toolName);
    if (s) {
      this.pinnedSkill = s.targetTool;
      return true;
    }
    return false;
  }

  public clearPin(): void {
    this.pinnedSkill = null;
  }

  public getPinnedSkill(): string | null {
    return this.pinnedSkill;
  }

  public predictTools(userPrompt: string): string[] {
    const words = new Set(userPrompt.toLowerCase().split(/\s+/).filter(Boolean));
    const predicted: string[] = [];
    for (const [kw, tools] of Object.entries(INTENT_MAP)) {
      if (!words.has(kw)) continue;
      for (const t of tools) {
        if (!predicted.includes(t)) predicted.push(t);
      }
    }
    return predicted;
  }

  public selectCard(
    userPrompt: string,
    lastFailedTool: string | null,
    recentTools: string[],
    budget: number = 250
  ): ToolSkill | null {
    // 1. Pinned skill manuale vince sempre
    if (this.pinnedSkill) {
      const sk = this.lookup(this.pinnedSkill);
      if (sk && sk.tokenCost <= budget) return sk;
    }

    // 2. Error recovery (priorità massima automatica)
    if (lastFailedTool) {
      const sk = this.lookup(lastFailedTool);
      if (sk && sk.tokenCost <= budget) return sk;
    }

    // 3. Recency (ultimo tool usato)
    for (const name of recentTools.slice(0, 2)) {
      const sk = this.lookup(name);
      if (sk && sk.tokenCost <= budget) return sk;
    }

    // 4. Intent prediction
    for (const name of this.predictTools(userPrompt)) {
      const sk = this.lookup(name);
      if (sk && sk.tokenCost <= budget) return sk;
    }

    return null;
  }
}
