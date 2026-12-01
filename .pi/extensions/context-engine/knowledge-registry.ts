// knowledge-registry.ts - Registro e Scoring di Protocolli e Knowledge Cards

import { readdirSync, readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { parseSkillFile } from "../skill-inject/frontmatter.ts";

export interface KnowledgeEntry {
  topic: string;
  body: string;
  tokenCost: number;
  keywords: string[];
  requiresTools: string[];
}

export class KnowledgeRegistry {
  private entries: Map<string, KnowledgeEntry> = new Map();
  private loaded: boolean = false;
  private minScoreThreshold: number = 2.0;

  constructor() {
    this.loadEntries();
  }

  private dirs(): string[] {
    const here = dirname(fileURLToPath(import.meta.url));
    const repo = join(here, "..", "..", "..");
    return [join(repo, "skills", "knowledge"), join(repo, "skills", "protocols")];
  }

  public loadEntries(): void {
    if (this.loaded) return;
    this.loaded = true;
    for (const dir of this.dirs()) {
      if (!existsSync(dir)) continue;
      try {
        for (const file of readdirSync(dir)) {
          if (!file.endsWith(".md")) continue;
          const fullPath = join(dir, file);
          const parsed = parseSkillFile(readFileSync(fullPath, "utf-8"));
          if (!parsed) continue;
          const fm = parsed.frontmatter;
          const topic = (typeof fm.topic === "string" ? fm.topic : "") ||
                        (typeof fm.name === "string" ? fm.name : "") ||
                        file.replace(/\.md$/i, "");
          if (!topic || !parsed.body) continue;
          let cost = typeof fm.token_cost === "number" ? fm.token_cost : 200;
          if (cost > 450) cost = 450;
          let keywords = Array.isArray(fm.keywords)
            ? (fm.keywords as string[]).map((k) => k.toLowerCase())
            : [];
          if (keywords.length === 0) {
            const rawText = `${topic} ${fm.description || ""}`.toLowerCase();
            const words = rawText.replace(/[^a-z0-9_-]/g, " ").split(/\s+/).filter((w) => w.length > 2);
            keywords = Array.from(new Set(words));
          }
          const requiresTools = Array.isArray(fm.requires_tools)
            ? (fm.requires_tools as string[])
            : [];
          this.entries.set(topic, { topic, body: parsed.body, tokenCost: cost, keywords, requiresTools });
        }
      } catch {
        // ignora errori lettura directory
      }
    }
  }

  public score(prompt: string, entry: KnowledgeEntry): number {
    if (entry.keywords.length === 0) return 0;
    const textLower = prompt.toLowerCase();
    const words = new Set(textLower.split(/\s+/).filter(Boolean));
    let s = 0;
    for (const kw of entry.keywords) {
      if (kw.includes(" ")) {
        if (textLower.includes(kw)) s += 2.0;
      } else {
        if (words.has(kw)) s += 1.0;
      }
    }
    return s;
  }

  public selectTop(prompt: string, budget: number = 400): KnowledgeEntry | null {
    const scored: Array<{ score: number; entry: KnowledgeEntry }> = [];
    for (const e of this.entries.values()) {
      const s = this.score(prompt, e);
      if (s >= this.minScoreThreshold) scored.push({ score: s, entry: e });
    }
    if (scored.length === 0) return null;
    scored.sort((a, b) => b.score - a.score);

    for (const { entry } of scored) {
      if (entry.tokenCost <= budget) return entry;
    }
    return null;
  }
}
