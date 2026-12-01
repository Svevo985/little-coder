import { describe, it, expect, beforeEach } from "vitest";
import { DynamicContextArbitrator } from "./dynamic-arbitrator.ts";
import { SkillRegistry } from "./skill-registry.ts";
import { KnowledgeRegistry } from "./knowledge-registry.ts";
import { SessionContextManager } from "./session-context.ts";
import { InjectedContextItem, DEFAULT_BUDGET_CONFIG } from "./types.ts";
import contextEngineExtension from "./index.ts";

describe("Centralized Context Engine - DynamicContextArbitrator", () => {
  let arbitrator: DynamicContextArbitrator;

  beforeEach(() => {
    arbitrator = new DynamicContextArbitrator(DEFAULT_BUDGET_CONFIG);
  });

  it("returns empty result on empty candidates", () => {
    const res = arbitrator.packTurnContext([]);
    expect(res.shouldEmit).toBe(false);
    expect(res.content).toBe("");
    expect(res.totalTokens).toBe(0);
  });

  it("packs candidates respecting budget and priority", () => {
    const items: InjectedContextItem[] = [
      { id: "protocol-1", category: "protocol", priority: 4, tokenEstimate: 300, content: "Protocol info" },
      { id: "recovery-1", category: "recovery", priority: 1, tokenEstimate: 200, content: "Recovery info" },
      { id: "skill-1", category: "tool_skill", priority: 3, tokenEstimate: 150, content: "Skill info" },
    ];

    const res = arbitrator.packTurnContext(items);
    expect(res.shouldEmit).toBe(true);
    expect(res.acceptedItems).toEqual(["recovery-1", "skill-1", "protocol-1"]);
    expect(res.totalTokens).toBe(650);
    expect(res.content).toContain("Recovery info");
    expect(res.content).toContain("Skill info");
    expect(res.content).toContain("Protocol info");
  });

  it("drops lower priority items when exceeding maxDynamicTailTokens", () => {
    const tightArbitrator = new DynamicContextArbitrator({
      ...DEFAULT_BUDGET_CONFIG,
      maxDynamicTailTokens: 300,
    });

    const items: InjectedContextItem[] = [
      { id: "protocol-low", category: "protocol", priority: 4, tokenEstimate: 200, content: "Low priority" },
      { id: "recovery-high", category: "recovery", priority: 1, tokenEstimate: 200, content: "High priority recovery" },
    ];

    const res = tightArbitrator.packTurnContext(items);
    expect(res.shouldEmit).toBe(true);
    expect(res.acceptedItems).toEqual(["recovery-high"]);
    expect(res.content).toContain("High priority recovery");
    expect(res.content).not.toContain("Low priority");
  });

  it("suppresses emission on identical consecutive turns (byte-level dedupe)", () => {
    const items: InjectedContextItem[] = [
      { id: "skill-edit", category: "tool_skill", priority: 3, tokenEstimate: 100, content: "Edit skill card" },
    ];

    const first = arbitrator.packTurnContext(items);
    expect(first.shouldEmit).toBe(true);

    const second = arbitrator.packTurnContext(items);
    expect(second.shouldEmit).toBe(false);
    expect(second.content).toBe("");

    // After resetTurnState (e.g. after compaction or change), it can emit again
    arbitrator.resetTurnState();
    const third = arbitrator.packTurnContext(items);
    expect(third.shouldEmit).toBe(true);
  });
});

describe("Centralized Context Engine - SkillRegistry & KnowledgeRegistry", () => {
  it("loads tool skills from disk and matches intent", () => {
    const registry = new SkillRegistry();
    const predicted = registry.predictTools("please edit and fix this function");
    expect(predicted).toContain("edit");
  });

  it("prioritizes error recovery for last failed tool", () => {
    const registry = new SkillRegistry();
    const card = registry.selectCard("implement something", "Edit", ["Read"], 300);
    expect(card).toBeDefined();
    expect(card?.targetTool.toLowerCase()).toBe("edit");
  });

  it("supports user skill pinning", () => {
    const registry = new SkillRegistry();
    const pinned = registry.pinSkill("Read");
    expect(pinned).toBe(true);
    expect(registry.getPinnedSkill()?.toLowerCase()).toBe("read");

    const card = registry.selectCard("edit something else", null, [], 300);
    expect(card?.targetTool.toLowerCase()).toBe("read");

    registry.clearPin();
    expect(registry.getPinnedSkill()).toBeNull();
  });

  it("loads and scores knowledge protocol cards", () => {
    const kr = new KnowledgeRegistry();
    const score = kr.score("we need to research in wikipedia and cite facts", {
      topic: "research",
      body: "research protocol",
      tokenCost: 200,
      keywords: ["research", "wikipedia", "cite"],
      requiresTools: [],
    });
    expect(score).toBeGreaterThanOrEqual(3.0);
  });
});

describe("Centralized Context Engine - SessionContextManager", () => {
  it("builds or loads bounded Level 1 Architecture Index (< 2500 tokens)", () => {
    const mgr = new SessionContextManager();
    const ctx = mgr.getOrBuildArchitectureIndex();
    expect(ctx.isWarm).toBe(true);
    expect(ctx.architectureMap.length).toBeGreaterThan(50);
    expect(ctx.tokensEstimate).toBeLessThan(2500);
  });
});

describe("Centralized Context Engine - Pi Extension Hooks", () => {
  it("registers required lifecycle hooks and commands", () => {
    const handlers: Record<string, Function[]> = {};
    const commands: Record<string, any> = {};

    const mockPi: any = {
      on: (event: string, handler: Function) => {
        if (!handlers[event]) handlers[event] = [];
        handlers[event].push(handler);
      },
      registerCommand: (name: string, def: any) => {
        commands[name] = def;
      },
    };

    contextEngineExtension(mockPi);

    expect(handlers["session_start"]).toBeDefined();
    expect(handlers["tool_result"]).toBeDefined();
    expect(handlers["before_agent_start"]).toBeDefined();
    expect(handlers["session_compact"]).toBeDefined();
    expect(commands["cce"]).toBeDefined();
  });

  it("emits single tail message on before_agent_start", async () => {
    const handlers: Record<string, Function[]> = {};
    const mockPi: any = {
      on: (event: string, handler: Function) => {
        if (!handlers[event]) handlers[event] = [];
        handlers[event].push(handler);
      },
      registerCommand: () => {},
    };

    contextEngineExtension(mockPi);

    const mockCtx: any = { cwd: process.cwd(), ui: { notify: () => {} } };

    // Simulate session start
    for (const h of handlers["session_start"] || []) {
      await h({}, mockCtx);
    }

    // Simulate before_agent_start with a prompt asking to edit code
    let result: any = null;
    for (const h of handlers["before_agent_start"] || []) {
      result = await h({ prompt: "please edit this file" }, mockCtx);
    }

    expect(result).toBeDefined();
    expect(result.message).toBeDefined();
    expect(result.message.customType).toBe("lc-context-engine");
    expect(result.message.display).toBe(false);
    expect(result.message.content).toContain("<!-- CCE_TURN_CONTEXT_START -->");
    expect(result.systemPrompt).toContain("LEVEL 1 ARCHITECTURE INDEX");
  });

  it("coordinates with legacy extensions to prevent duplicate injection", async () => {
    const cceHandlers: Record<string, Function[]> = {};
    const mockPi: any = {
      on: (event: string, handler: Function) => {
        if (!cceHandlers[event]) cceHandlers[event] = [];
        cceHandlers[event].push(handler);
      },
      registerCommand: () => {},
    };

    contextEngineExtension(mockPi);
    const mockCtx: any = { cwd: process.cwd(), ui: { notify: () => {} } };

    const event: any = {
      prompt: "please edit this code and fix bug",
      systemPrompt: "BASE SYSTEM PROMPT",
      systemPromptOptions: {},
    };

    // Run CCE before_agent_start
    for (const h of cceHandlers["before_agent_start"] || []) {
      await h(event, mockCtx);
    }

    // Verify CCE activated coordination flag
    expect(event.systemPromptOptions.littleCoder.cceActive).toBe(true);

    // Verify skill-inject yields when cceActive is true
    const { default: setupSkillInject } = await import("../skill-inject/index.ts");
    const skillHandlers: Record<string, Function[]> = {};
    setupSkillInject({
      on: (name: string, h: Function) => {
        if (!skillHandlers[name]) skillHandlers[name] = [];
        skillHandlers[name].push(h);
      },
      registerCommand: () => {},
    } as any);

    const skillResult = await skillHandlers["before_agent_start"][0](event, mockCtx);
    expect(skillResult).toBeUndefined();

    // Verify knowledge-inject yields when cceActive is true
    const { default: setupKnowledgeInject } = await import("../knowledge-inject/index.ts");
    const knowledgeHandlers: Record<string, Function[]> = {};
    setupKnowledgeInject({
      on: (name: string, h: Function) => {
        if (!knowledgeHandlers[name]) knowledgeHandlers[name] = [];
        knowledgeHandlers[name].push(h);
      },
      registerCommand: () => {},
    } as any);

    const knowledgeResult = await knowledgeHandlers["before_agent_start"][0](event, mockCtx);
    expect(knowledgeResult).toBeUndefined();

    // Verify role-arsenal yields when cceActive is true
    const { default: setupRoleArsenal } = await import("../role-arsenal/index.ts");
    const roleHandlers: Record<string, Function[]> = {};
    setupRoleArsenal({
      on: (name: string, h: Function) => {
        if (!roleHandlers[name]) roleHandlers[name] = [];
        roleHandlers[name].push(h);
      },
      registerCommand: () => {},
      registerTool: () => {},
    } as any);

    const roleResult = await roleHandlers["before_agent_start"][0](event, mockCtx);
    expect(roleResult).toBeUndefined();
  });
});
