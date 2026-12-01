import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type, type TSchema } from "@sinclair/typebox";
import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export interface McpServerConfig {
  command?: string;
  args?: string[];
  env?: Record<string, string>;
  transport?: "stdio" | "streamable-http" | "sse";
  lifecycle?: "eager" | "lazy";
  requestTimeoutMs?: number;
}

export interface MergedMcpConfig {
  toolPrefix: string;
  requestTimeoutMs: number;
  servers: Record<string, McpServerConfig>;
}

function readJsonSafe(filePath: string): any {
  try {
    if (!existsSync(filePath)) return null;
    return JSON.parse(readFileSync(filePath, "utf-8"));
  } catch {
    return null;
  }
}

export function loadMergedMcpConfig(cwd: string, homeDir = homedir()): MergedMcpConfig {
  const candidates = [
    join(homeDir, ".pi", "agent", "mcp.json"),
    join(homeDir, ".config", "little-coder", "mcp.json"),
    join(cwd, ".pi", "mcp.json"),
  ];

  let toolPrefix = "mcp";
  let requestTimeoutMs = 60000;
  const servers: Record<string, McpServerConfig> = {};

  for (const path of candidates) {
    const raw = readJsonSafe(path);
    if (!raw || typeof raw !== "object") continue;
    if (typeof raw.settings?.toolPrefix === "string" && /^[a-zA-Z0-9_]+$/.test(raw.settings.toolPrefix)) {
      toolPrefix = raw.settings.toolPrefix;
    }
    if (typeof raw.settings?.requestTimeoutMs === "number" && raw.settings.requestTimeoutMs > 0) {
      requestTimeoutMs = raw.settings.requestTimeoutMs;
    }
    if (raw.mcpServers && typeof raw.mcpServers === "object") {
      for (const [name, cfg] of Object.entries(raw.mcpServers)) {
        if (cfg && typeof cfg === "object") {
          servers[name] = cfg as McpServerConfig;
        }
      }
    }
  }

  return { toolPrefix, requestTimeoutMs, servers };
}

export function jsonSchemaToTypebox(schema: any, depth = 0): TSchema {
  if (!schema || typeof schema !== "object" || depth > 8) {
    return Type.Any();
  }
  const desc = typeof schema.description === "string" ? { description: schema.description } : {};
  if (Array.isArray(schema.enum) && schema.enum.every((v: unknown) => typeof v === "string")) {
    return Type.Union(
      schema.enum.map((v: string) => Type.Literal(v)),
      desc,
    );
  }
  const t = Array.isArray(schema.type)
    ? schema.type.find((x: string) => x !== "null")
    : schema.type;

  switch (t) {
    case "string":
      return Type.String(desc);
    case "number":
      return Type.Number(desc);
    case "integer":
      return Type.Integer(desc);
    case "boolean":
      return Type.Boolean(desc);
    case "array":
      return Type.Array(jsonSchemaToTypebox(schema.items, depth + 1), desc);
    case "object": {
      const properties = schema.properties as Record<string, any> | undefined;
      if (!properties) return Type.Record(Type.String(), Type.Any(), desc);
      const req = new Set<string>(Array.isArray(schema.required) ? schema.required : []);
      const props: Record<string, TSchema> = {};
      for (const [k, v] of Object.entries(properties)) {
        const converted = jsonSchemaToTypebox(v, depth + 1);
        props[k] = req.has(k) ? converted : Type.Optional(converted);
      }
      return Type.Object(props, desc);
    }
    default:
      return Type.Any(desc);
  }
}

export function sanitizeToolName(prefix: string, server: string, tool: string): string {
  return `${prefix}_${server}_${tool}`.replace(/[^a-zA-Z0-9_]/g, "_").slice(0, 64);
}

export function shouldAutoStartServer(
  name: string,
  cfg: McpServerConfig,
  cwd: string,
  env: NodeJS.ProcessEnv = process.env,
): { start: boolean; reason?: string } {
  if (cfg.transport && cfg.transport !== "stdio") {
    return { start: false, reason: `transport '${cfg.transport}' not handled by stdio bridge` };
  }
  if (!cfg.command) {
    return { start: false, reason: "missing command" };
  }
  if (cfg.lifecycle !== "eager") {
    return { start: false, reason: "lazy (use /mcp:start to connect)" };
  }
  // Avoid duplicating 25 playwright-mcp tools when Little-Coder's native Browser*
  // extension is loaded, unless explicitly enabled.
  if (name === "playwright" && env.LITTLE_CODER_ENABLE_PLAYWRIGHT_MCP !== "1") {
    return {
      start: false,
      reason: "native Browser* Playwright extension active (set LITTLE_CODER_ENABLE_PLAYWRIGHT_MCP=1 or /mcp:start playwright)",
    };
  }
  if (name === "codegraph" && env.LITTLE_CODER_MCP_FORCE_CODEGRAPH !== "1") {
    if (!existsSync(join(cwd, ".codegraph"))) {
      return { start: false, reason: "no .codegraph/ directory in workspace" };
    }
  }
  return { start: true };
}

interface ActiveMcpServer {
  name: string;
  cfg: McpServerConfig;
  proc: ChildProcess | null;
  state: "connected" | "error" | "skipped" | "stopped";
  reason?: string;
  tools: string[];
  nextId: number;
  pending: Map<number, { resolve: (v: any) => void; reject: (e: Error) => void; timer: NodeJS.Timeout }>;
  stderr: string;
}

export default function (pi: ExtensionAPI) {
  const servers = new Map<string, ActiveMcpServer>();
  const registeredTools = new Set<string>();

  function sendJsonRpc(srv: ActiveMcpServer, method: string, params: Record<string, any>, timeoutMs: number): Promise<any> {
    if (!srv.proc || !srv.proc.stdin || srv.proc.stdin.destroyed) {
      return Promise.reject(new Error(`MCP server '${srv.name}' is not running`));
    }
    const id = srv.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        srv.pending.delete(id);
        reject(new Error(`MCP timeout (${srv.name}:${method}) after ${timeoutMs}ms`));
      }, timeoutMs);
      srv.pending.set(id, { resolve, reject, timer });
      srv.proc!.stdin!.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
    });
  }

  async function startServer(name: string, cfg: McpServerConfig, prefix: string, defaultTimeoutMs: number, cwd: string) {
    const existing = servers.get(name);
    if (existing?.proc) {
      try { existing.proc.kill(); } catch {}
    }

    const srv: ActiveMcpServer = {
      name,
      cfg,
      proc: null,
      state: "stopped",
      tools: [],
      nextId: 1,
      pending: new Map(),
      stderr: "",
    };
    servers.set(name, srv);

    if (!cfg.command) {
      srv.state = "error";
      srv.reason = "missing command";
      return;
    }

    const timeoutMs = cfg.requestTimeoutMs ?? defaultTimeoutMs;
    try {
      const proc = spawn(cfg.command, cfg.args ?? [], {
        cwd,
        env: { ...process.env, ...(cfg.env ?? {}) },
        stdio: ["pipe", "pipe", "pipe"],
      });
      srv.proc = proc;

      let buf = "";
      proc.stdout.on("data", (chunk: Buffer) => {
        buf += chunk.toString("utf-8");
        const lines = buf.split("\n");
        buf = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          try {
            const msg = JSON.parse(line);
            if (msg.id !== undefined && srv.pending.has(msg.id)) {
              const req = srv.pending.get(msg.id)!;
              srv.pending.delete(msg.id);
              clearTimeout(req.timer);
              if (msg.error) {
                req.reject(new Error(msg.error.message || JSON.stringify(msg.error)));
              } else {
                req.resolve(msg.result);
              }
            }
          } catch {
            // ignore non-JSON stdout
          }
        }
      });

      proc.stderr.on("data", (chunk: Buffer) => {
        srv.stderr = (srv.stderr + chunk.toString("utf-8")).slice(-2000);
      });

      const failPending = (reason: string) => {
        for (const [id, req] of srv.pending.entries()) {
          clearTimeout(req.timer);
          req.reject(new Error(reason));
          srv.pending.delete(id);
        }
      };

      proc.on("error", (err) => {
        srv.state = "error";
        srv.reason = err.message;
        srv.proc = null;
        failPending(`MCP server '${name}' error: ${err.message}`);
      });

      proc.on("exit", (code, signal) => {
        srv.proc = null;
        if (srv.state === "connected") {
          srv.state = "stopped";
          srv.reason = `exited (code=${code}, signal=${signal})`;
        }
        failPending(`MCP server '${name}' exited (code=${code})`);
      });

      await sendJsonRpc(
        srv,
        "initialize",
        {
          protocolVersion: "2024-11-05",
          capabilities: {},
          clientInfo: { name: "little-coder-mcp-bridge", version: "1.0" },
        },
        Math.min(timeoutMs, 15000),
      );
      proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n");

      const listRes = await sendJsonRpc(srv, "tools/list", {}, Math.min(timeoutMs, 15000));
      const toolsList = Array.isArray(listRes?.tools) ? listRes.tools : [];

      for (const t of toolsList) {
        const piName = sanitizeToolName(prefix, name, t.name);
        srv.tools.push(piName);
        if (registeredTools.has(piName)) continue;
        registeredTools.add(piName);

        const paramsSchema = jsonSchemaToTypebox(t.inputSchema);
        pi.registerTool({
          name: piName,
          label: `${name}:${t.name}`,
          description: `[MCP:${name}] ${t.description || t.name}`,
          parameters: paramsSchema as any,
          async execute(_id, params: Record<string, any>) {
            const active = servers.get(name);
            if (!active || active.state !== "connected" || !active.proc) {
              await startServer(name, cfg, prefix, defaultTimeoutMs, cwd);
            }
            const current = servers.get(name);
            if (!current || !current.proc) {
              return {
                content: [{ type: "text" as const, text: `MCP server '${name}' unavailable: ${current?.reason || "not running"}` }],
                details: {},
                isError: true,
              };
            }
            try {
              const res = await sendJsonRpc(
                current,
                "tools/call",
                { name: t.name, arguments: params ?? {} },
                timeoutMs,
              );
              const out = Array.isArray(res?.content)
                ? res.content.map((c: any) => (typeof c === "string" ? c : c.text || JSON.stringify(c))).join("\n")
                : JSON.stringify(res, null, 2);
              return {
                content: [{ type: "text" as const, text: out || "(no output)" }],
                details: res ?? {},
                ...(res?.isError ? { isError: true } : {}),
              };
            } catch (err: any) {
              return {
                content: [{ type: "text" as const, text: `MCP error (${piName}): ${err?.message ?? err}` }],
                details: {},
                isError: true,
              };
            }
          },
        });
      }

      srv.state = "connected";
      if (
        srv.tools.length > 0 &&
        typeof (pi as any).getActiveTools === "function" &&
        typeof (pi as any).setActiveTools === "function"
      ) {
        const currentActive: string[] = (pi as any).getActiveTools() || [];
        (pi as any).setActiveTools(Array.from(new Set([...currentActive, ...srv.tools])));
      }
    } catch (err: any) {
      srv.state = "error";
      srv.reason = err?.message ?? String(err);
      if (srv.proc) {
        try { srv.proc.kill(); } catch {}
        srv.proc = null;
      }
    }
  }

  async function stopAll() {
    for (const srv of servers.values()) {
      for (const [id, req] of srv.pending.entries()) {
        clearTimeout(req.timer);
        req.reject(new Error("session shutdown"));
        srv.pending.delete(id);
      }
      if (srv.proc) {
        try { srv.proc.kill(); } catch {}
        srv.proc = null;
      }
    }
  }

  pi.on("session_start", async (_event, ctx) => {
    if (process.env.LITTLE_CODER_SUBAGENT === "1" || process.env.LITTLE_CODER_DISABLE_MCP === "1") {
      return;
    }
    const cwd = ctx?.cwd || process.cwd();
    const merged = loadMergedMcpConfig(cwd);
    const entries = Object.entries(merged.servers);
    if (entries.length === 0) return;

    await Promise.allSettled(
      entries.map(async ([name, cfg]) => {
        const decision = shouldAutoStartServer(name, cfg, cwd);
        if (!decision.start) {
          servers.set(name, {
            name,
            cfg,
            proc: null,
            state: "skipped",
            reason: decision.reason,
            tools: [],
            nextId: 1,
            pending: new Map(),
            stderr: "",
          });
          return;
        }
        await startServer(name, cfg, merged.toolPrefix, merged.requestTimeoutMs, cwd);
      }),
    );
  });

  pi.on("session_shutdown", async () => {
    await stopAll();
  });

  pi.registerCommand("mcp", {
    description: "Show status of configured MCP servers in Little-Coder",
    handler: async (_args, ctx) => {
      if (servers.size === 0) {
        ctx.ui.notify("No MCP servers configured.", "info");
        return;
      }
      const lines: string[] = ["MCP Servers:"];
      for (const s of servers.values()) {
        const detail = s.state === "connected" ? `${s.tools.length} tools` : (s.reason || "");
        lines.push(`- ${s.name}: ${s.state}${detail ? ` (${detail})` : ""}`);
      }
      ctx.ui.notify(lines.join("\n"), "info");
    },
  });

  pi.registerCommand("mcp:start", {
    description: "Start a configured MCP server on demand. Usage: /mcp:start <name>",
    handler: async (args, ctx) => {
      const name = args.trim();
      if (!name) {
        ctx.ui.notify("Usage: /mcp:start <server-name>", "error");
        return;
      }
      const cwd = ctx.cwd || process.cwd();
      const merged = loadMergedMcpConfig(cwd);
      const cfg = merged.servers[name];
      if (!cfg) {
        ctx.ui.notify(`Unknown MCP server: ${name}`, "error");
        return;
      }
      await startServer(name, cfg, merged.toolPrefix, merged.requestTimeoutMs, cwd);
      const srv = servers.get(name);
      if (srv?.state === "connected") {
        ctx.ui.notify(`Started MCP '${name}' (${srv.tools.length} tools)`, "info");
      } else {
        ctx.ui.notify(`Failed to start MCP '${name}': ${srv?.reason || "unknown error"}`, "error");
      }
    },
  });

  process.on("exit", () => {
    for (const srv of servers.values()) {
      if (srv.proc) {
        try { srv.proc.kill(); } catch {}
      }
    }
  });
}
