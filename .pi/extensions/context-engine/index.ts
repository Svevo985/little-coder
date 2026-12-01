// index.ts - Centralized Context Engine (CCE) Extension Entrypoint

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { DynamicContextArbitrator } from "./dynamic-arbitrator.ts";
import { SessionContextManager } from "./session-context.ts";
import { SkillRegistry } from "./skill-registry.ts";
import { KnowledgeRegistry } from "./knowledge-registry.ts";
import { WatchdogBridge } from "./watchdog-bridge.ts";
import { InjectedContextItem } from "./types.ts";
import { contextEngineResult } from "../_shared/inject.ts";
import { getActivePhase } from "../_shared/session-phase.ts";
import { renderOrderedArsenalGuidance } from "../role-arsenal/arsenal-registry.ts";

const RESEARCH_TRIGGERS = [
  /\bbrows(?:e|ing|er)\b/i,
  /\bonline\b/i,
  /\bresearch(?:ing)?\b/i,
  /\blook\s+up\b/i,
  /\blookup\b/i,
  /\bsearch\s+(?:the|for)\b/i,
  /\bweb\s*search\b/i,
  /\bwikipedia\b/i,
  /\bwebsite\b/i,
  /\bweb\s*page\b/i,
  /\bgoogle\b/i,
  /\bcite|citation\b/i,
  /\bfact[-\s]?check/i,
];

function looksLikeResearchTask(text: string): boolean {
  if (!text) return false;
  for (const re of RESEARCH_TRIGGERS) {
    if (re.test(text)) return true;
  }
  return false;
}

export default function (pi: ExtensionAPI) {
  const arbitrator = new DynamicContextArbitrator();
  const sessionManager = new SessionContextManager();
  const skillRegistry = new SkillRegistry();
  const knowledgeRegistry = new KnowledgeRegistry();
  const watchdogBridge = new WatchdogBridge(arbitrator);

  const recentTools: string[] = [];
  let lastFailedTool: string | null = null;

  // ── Hook: session_start ──────────────────────────────────────────────────
  // Riscalda la cache degli indici e genera la Level 1 RepoMap immutabile (< 2500 tok)
  pi.on("session_start", async (_event, ctx) => {
    recentTools.length = 0;
    lastFailedTool = null;
    arbitrator.resetTurnState();
    sessionManager.getOrBuildArchitectureIndex((ctx as any)?.cwd);
  });

  // ── Hook: tool_result ────────────────────────────────────────────────────
  // Traccia la recency dei tool e cattura il fallimento per priorità 1 error recovery
  pi.on("tool_result", async (event: any) => {
    const name = event?.toolName || event?.name;
    if (typeof name === "string") {
      const idx = recentTools.indexOf(name);
      if (idx !== -1) recentTools.splice(idx, 1);
      recentTools.unshift(name);
      if (recentTools.length > 8) recentTools.length = 8;
    }
    const isError = event?.isError === true;
    lastFailedTool = isError && typeof name === "string" ? name : null;
  });

  // ── Hook: session_compact ────────────────────────────────────────────────
  // Coordina il reset con watchdog ed evidence-compact
  pi.on("session_compact", async () => {
    watchdogBridge.handleSessionCompact();
  });

  // ── Hook: before_agent_start ─────────────────────────────────────────────
  // Arbitraggio unificato con Knapsack (< 1200 tok) e singolo tail message deduplicato
  pi.on("before_agent_start", async (event, ctx) => {
    const opts: any = (event as any).systemPromptOptions ?? {};
    if (!opts.littleCoder) opts.littleCoder = {};
    // Segnala a tutte le estensioni legacy che CCE governa l'intero contesto del turno
    opts.littleCoder.cceActive = true;

    const prompt = event.prompt ?? "";
    const candidates: InjectedContextItem[] = [];

    // 1. Level 1 Architecture Index statico per il System Prompt (preserva KV-Cache)
    const arch = sessionManager.getOrBuildArchitectureIndex((ctx as any)?.cwd);
    let staticSystemPrompt = event.systemPrompt ?? "";
    if (arch.architectureMap && !staticSystemPrompt.includes("<!-- ARCHITECTURE_INDEX_LEVEL1_START -->")) {
      staticSystemPrompt = `${staticSystemPrompt}\n\n${arch.architectureMap}`;
    }

    // 2. Priorità 1: Error Recovery (se l'ultimo tool ha fallito)
    if (lastFailedTool) {
      const card = skillRegistry.lookup(lastFailedTool);
      if (card) {
        candidates.push({
          id: `recovery-${card.targetTool}`,
          category: "recovery",
          priority: 1,
          tokenEstimate: card.tokenCost,
          content: `### ⚠️ Tool Recovery Directive (${card.targetTool})\nL'ultimo tentativo con '${card.targetTool}' ha restituito un errore. Consulta la guida:\n${card.body}`,
        });
      }
    }

    // 3. Priorità 2: Role Guidance della fase attiva (PLANNER, CODER, CRITIC)
    try {
      const phase = getActivePhase();
      const roleBlock = renderOrderedArsenalGuidance(phase);
      if (roleBlock) {
        candidates.push({
          id: `role-${phase}`,
          category: "role",
          priority: 2,
          tokenEstimate: Math.ceil(roleBlock.length / 3.5),
          content: roleBlock,
        });
      }
    } catch {
      // best-effort se role-arsenal non è inizializzato
    }

    // 4. Priorità 2: Research Directive se il task richiede ricerca
    if (looksLikeResearchTask(prompt)) {
      candidates.push({
        id: "directive-research",
        category: "directive",
        priority: 2,
        tokenEstimate: 120,
        content:
          "### 🌐 Research-First Directive\nQuesto task richiede consultazione. Raccogli i fatti dai sorgenti o documentazione prima di modificare codice.",
      });
    }

    // 5. Priorità 3: Targeted Tool Skill (1 card max in base a intento/recency)
    const skillCard = skillRegistry.selectCard(prompt, lastFailedTool, recentTools, 250);
    if (skillCard && !candidates.some((c) => c.id.endsWith(skillCard.targetTool))) {
      candidates.push({
        id: `skill-${skillCard.targetTool}`,
        category: "tool_skill",
        priority: 3,
        tokenEstimate: skillCard.tokenCost,
        content: `### 🛠️ Tool Guidance: ${skillCard.targetTool}\n${skillCard.body}`,
      });
    }

    // 6. Priorità 4: Protocol / Domain Knowledge (1 card max con score >= 2.0)
    const protocol = knowledgeRegistry.selectTop(prompt, 350);
    if (protocol) {
      candidates.push({
        id: `protocol-${protocol.topic}`,
        category: "protocol",
        priority: 4,
        tokenEstimate: protocol.tokenCost,
        content: `### 📋 Protocol & Algorithm Reference: ${protocol.topic}\n${protocol.body}`,
      });
    }

    const res = arbitrator.packTurnContext(candidates);

    if (res.shouldEmit && res.acceptedItems.length > 0) {
      try {
        (ctx as any)?.ui?.notify?.(
          `cce: +${res.acceptedItems.length} [${res.acceptedItems.join(", ")}] (~${res.totalTokens} tok)`,
          "info"
        );
      } catch {
        // best-effort
      }
    }

    // Restituisce il System Prompt con Level 1 Architecture Index e il tail message deduplicato
    return contextEngineResult("lc-context-engine", res.content, staticSystemPrompt);
  });

  // ── Comando /cce ─────────────────────────────────────────────────────────
  pi.registerCommand("cce", {
    description: "Status del Centralized Context Engine (CCE) e budget di contesto",
    handler: async (args: string, ctx: any) => {
      const sub = (args || "").trim().toLowerCase();
      if (sub === "skills") {
        ctx.ui?.notify?.(`CCE Skill Registry: loaded`, "info");
        return;
      }
      const arch = sessionManager.getOrBuildArchitectureIndex((ctx as any)?.cwd);
      ctx.ui?.notify?.(
        `CCE Status: Active | Level 1 RepoMap: ${arch.tokensEstimate} tok | KV-Cache: Protected`,
        "info"
      );
    },
  });
}
