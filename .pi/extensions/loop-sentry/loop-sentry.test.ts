import { describe, it, expect, beforeEach } from "vitest";
import setupLoopSentry from "./index.ts";

function setup() {
  const handlers: Record<string, ((...args: any[]) => any)[]> = {};
  const pi = {
    on(name: string, h: (...args: any[]) => any) {
      if (!handlers[name]) handlers[name] = [];
      handlers[name].push(h);
    },
  };
  setupLoopSentry(pi as any);
  return handlers;
}

function makeCtx() {
  const notifies: string[] = [];
  let aborted = false;
  return {
    notifies,
    ui: { notify: (m: string) => notifies.push(m) },
    abort: () => {
      aborted = true;
    },
    get isAborted() {
      return aborted;
    },
  };
}

describe("loop-sentry extension", () => {
  let handlers: Record<string, ((...args: any[]) => any)[]>;

  beforeEach(() => {
    handlers = setup();
    // Trigger session_start to reset state
    if (handlers["session_start"]) {
      for (const h of handlers["session_start"]) h({}, {});
    }
  });

  it("aborts execution after consecutive bash compilation errors", async () => {
    const ctx = makeCtx();
    const toolResultHandlers = handlers["tool_result"] || [];

    // 1st failure
    for (const h of toolResultHandlers) {
      await h(
        {
          toolName: "bash",
          isError: true,
          content: "[ERROR] COMPILATION ERROR in VisitPaginationService.java:[19,25]",
          details: { exitCode: 1 },
        },
        ctx,
      );
    }
    expect(ctx.isAborted).toBe(false);

    // 2nd failure
    for (const h of toolResultHandlers) {
      await h(
        {
          toolName: "bash",
          isError: true,
          content: "[ERROR] COMPILATION ERROR in VisitPaginationService.java:[19,30]",
          details: { exitCode: 1 },
        },
        ctx,
      );
    }
    expect(ctx.isAborted).toBe(false);

    // 3rd failure
    for (const h of toolResultHandlers) {
      await h(
        {
          toolName: "bash",
          isError: true,
          content: "[ERROR] COMPILATION ERROR in VisitPaginationService.java:[19,35]",
          details: { exitCode: 1 },
        },
        ctx,
      );
    }
    expect(ctx.isAborted).toBe(false);

    // 4th failure -> MUST ABORT
    for (const h of toolResultHandlers) {
      await h(
        {
          toolName: "bash",
          isError: true,
          content: "[ERROR] COMPILATION ERROR in VisitPaginationService.java:[19,40]",
          details: { exitCode: 1 },
        },
        ctx,
      );
    }
    expect(ctx.isAborted).toBe(true);
    expect(ctx.notifies.some((n) => n.includes("LITTLE CODER STOP PER LOOP"))).toBe(true);
  });

  it("resets failure counter on successful compilation", async () => {
    const ctx = makeCtx();
    const toolResultHandlers = handlers["tool_result"] || [];

    // 2 failures
    for (let i = 0; i < 2; i++) {
      for (const h of toolResultHandlers) {
        await h(
          {
            toolName: "bash",
            isError: true,
            content: "[ERROR] COMPILATION ERROR",
            details: { exitCode: 1 },
          },
          ctx,
        );
      }
    }
    expect(ctx.isAborted).toBe(false);

    // 1 success
    for (const h of toolResultHandlers) {
      await h(
        {
          toolName: "bash",
          isError: false,
          content: "BUILD SUCCESS",
          details: { exitCode: 0 },
        },
        ctx,
      );
    }

    // Another failure should not trigger abort yet (counter was reset)
    for (const h of toolResultHandlers) {
      await h(
        {
          toolName: "bash",
          isError: true,
          content: "[ERROR] COMPILATION ERROR",
          details: { exitCode: 1 },
        },
        ctx,
      );
    }
    expect(ctx.isAborted).toBe(false);
  });

  it("aborts when verbatim tool calls are repeated 3 times", async () => {
    const ctx = makeCtx();
    const toolCallHandlers = handlers["tool_call"] || [];

    const callPayload = {
      toolName: "edit",
      input: { path: "src/VisitService.java", edits: [{ oldText: "a", newText: "b" }] },
    };

    // Call 1
    for (const h of toolCallHandlers) await h(callPayload, ctx);
    expect(ctx.isAborted).toBe(false);

    // Call 2
    for (const h of toolCallHandlers) await h(callPayload, ctx);
    expect(ctx.isAborted).toBe(false);

    // Simula un errore restituito dal tool dopo Call 2
    const toolResultHandlers = handlers["tool_result"] || [];
    for (const h of toolResultHandlers) {
      await h({ toolName: "edit", isError: true, content: [{ type: "text", text: "Errore: stringa oldText non trovata" }] }, ctx);
    }

    // Call 3 e Call 4 -> bloccano la chiamata restituendo feedback anti-loop + errore al modello senza abortire
    let blockRes3: any;
    for (const h of toolCallHandlers) blockRes3 = await h(callPayload, ctx);
    expect(ctx.isAborted).toBe(false);
    expect(blockRes3?.block).toBe(true);
    expect(blockRes3?.reason).toContain("ANTI-LOOP FEEDBACK");
    expect(blockRes3?.reason).toContain("oldText non trovata");

    let blockRes4: any;
    for (const h of toolCallHandlers) blockRes4 = await h(callPayload, ctx);
    expect(ctx.isAborted).toBe(false);
    expect(blockRes4?.block).toBe(true);

    // Call 5 -> se ignora anche i feedback, scatta lo stop definitivo
    for (const h of toolCallHandlers) await h(callPayload, ctx);
    expect(ctx.isAborted).toBe(true);
    expect(ctx.notifies.some((n) => n.includes("STOP PER LOOP"))).toBe(true);
  });

  it("aborts when alternating two identical tool calls across turns (A, B, A, B, A, B)", async () => {
    const ctx = makeCtx();
    const toolCallHandlers = handlers["tool_call"] || [];
    const beforeStartHandlers = handlers["before_agent_start"] || [];

    const callA = {
      toolName: "edit",
      input: { path: "backend/database.js", edits: [{ oldText: "a", newText: "b" }] },
    };
    const callB = {
      toolName: "edit",
      input: { path: "backend/server.js", edits: [{ oldText: "c", newText: "d" }] },
    };

    // 5 turni alternati (A, B): al 3° e 4° invia feedback bloccante, al 5° arresta l'agente
    for (let turn = 0; turn < 5; turn++) {
      for (const h of beforeStartHandlers) await h({}, ctx);
      for (const h of toolCallHandlers) await h(callA, ctx);
      if (ctx.isAborted) break;
      for (const h of toolCallHandlers) await h(callB, ctx);
      if (ctx.isAborted) break;
    }

    expect(ctx.isAborted).toBe(true);
    expect(ctx.notifies.some((n) => n.includes("STOP PER LOOP"))).toBe(true);
  });

  it("aborts after 4 consecutive blocked mutations across different files in PLANNER", async () => {
    const ctx = makeCtx();
    const toolResultHandlers = handlers["tool_result"] || [];

    for (let i = 0; i < 4; i++) {
      for (const h of toolResultHandlers) {
        await h(
          {
            toolName: "edit",
            isError: true,
            content: `🛑 [BLOCCO PLANNER TDD]: Il file sorgente applicativo 'file${i}.js' è in SOLA LETTURA durante la fase PLANNER.`,
          },
          ctx,
        );
      }
    }

    expect(ctx.isAborted).toBe(true);
    expect(ctx.notifies.some((n) => n.includes("STOP PER LOOP"))).toBe(true);
  });

  it("does not false-positive block BrowserExtract / BrowserSnapshot / BrowserNavigate across E2E steps", async () => {
    const ctx = makeCtx();
    const toolCallHandlers = handlers["tool_call"] || [];
    const toolResultHandlers = handlers["tool_result"] || [];

    const nav = { toolName: "BrowserNavigate", input: { url: "http://localhost:5173/index.html", waitUntil: "networkidle" } };
    const extract = { toolName: "BrowserExtract", input: { cursor: "0", mode: "readable" } };
    const snap = { toolName: "BrowserSnapshot", input: {} };
    const click = { toolName: "BrowserClick", input: { text: "Fan", role: "button" } };

    for (let step = 0; step < 5; step++) {
      for (const call of [nav, extract, snap, click]) {
        let res: any;
        for (const h of toolCallHandlers) res = await h(call, ctx);
        expect(res?.block).not.toBe(true);
        for (const h of toolResultHandlers) {
          await h({ toolName: call.toolName, isError: false, content: [{ type: "text", text: "ok" }] }, ctx);
        }
      }
    }
    expect(ctx.isAborted).toBe(false);
  });
});
