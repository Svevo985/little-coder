import * as fs from "node:fs";
import * as path from "node:path";
import * as os from "node:os";

export interface SwapResult {
  ok: boolean;
  model_id?: string;
  port?: number;
  error?: string;
  reused?: boolean;
}

export function resolveManagerAuthHeaders(): Record<string, string> {
  const token = process.env.LITTLE_CODER_SERVER_TOKEN;
  if (token && token.trim()) {
    return {
      "Authorization": `Bearer ${token.trim()}`,
      "X-Manager-Token": token.trim(),
    };
  }
  try {
    const tokenPath = path.join(os.homedir(), ".config/little-coder/server.token");
    if (fs.existsSync(tokenPath)) {
      const fileToken = fs.readFileSync(tokenPath, "utf-8").trim();
      if (fileToken) {
        return {
          "Authorization": `Bearer ${fileToken}`,
          "X-Manager-Token": fileToken,
        };
      }
    }
  } catch {
    // Ignore error reading file
  }
  return {};
}

export function resolveManagerBaseUrl(): string {
  if (process.env.LITTLE_CODER_MANAGER_URL) {
    return process.env.LITTLE_CODER_MANAGER_URL.replace(/\/+$/, "");
  }
  const base = process.env.LLAMACPP_BASE_URL || "";
  if (base) {
    try {
      const u = new URL(base);
      return `${u.protocol}//${u.hostname}:8082`;
    } catch {
      // ignore malformed URL
    }
  }
  return "http://127.0.0.1:8082";
}

export function resolvePrimaryPort(): number {
  const base = process.env.LLAMACPP_BASE_URL || "";
  if (base) {
    try {
      const u = new URL(base);
      if (u.port) return parseInt(u.port, 10);
    } catch {
      // ignore
    }
  }
  return 8085;
}

function deriveModelPresetParams(modelIdentifier: string, requestedCtx?: number) {
  const low = modelIdentifier.toLowerCase();
  const isLiquid = low.includes("liquid") || low.includes("lfm");
  const isQwen27 = low.includes("qwen") && (low.includes("27b") || low.includes("q4"));
  const isOrnith9 = low.includes("ornith") && low.includes("9b");

  if (isLiquid) {
    return {
      ctx: requestedCtx || 131072,
      flash_attn: true,
      q4_kv: false, // Liquid LFM2.5 requires K:q8_0 / V:f16 or q8_0 (never q4_0)
      reasoning: 2048,
    };
  }
  if (isQwen27) {
    return {
      ctx: requestedCtx || 262144,
      flash_attn: true,
      q4_kv: true,
      reasoning: 1500,
    };
  }
  if (isOrnith9) {
    return {
      ctx: requestedCtx || 131072,
      flash_attn: true,
      q4_kv: true,
      reasoning: 2048,
    };
  }
  return {
    ctx: requestedCtx || 65536,
    flash_attn: true,
    q4_kv: false,
    reasoning: 1500,
  };
}

/**
 * Performs a single atomic VRAM swap on :8085 via llm_server_manager.py (:8082),
 * preserving exact MI50 launch flags (KV-cache type, reasoning budget, context window).
 */
export async function requestModelSwap(
  modelIdentifier: string,
  targetPort: number = resolvePrimaryPort(),
  ctxSize?: number,
  managerUrl: string = resolveManagerBaseUrl()
): Promise<SwapResult> {
  const endpoint = `${managerUrl.replace(/\/+$/, "")}/api/start-model`;
  const preset = deriveModelPresetParams(modelIdentifier, ctxSize);

  try {
    const payload = {
      model_name: modelIdentifier,
      port: targetPort,
      ctx: preset.ctx,
      flash_attn: preset.flash_attn,
      q4_kv: preset.q4_kv,
      reasoning: preset.reasoning,
    };

    const resp = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...resolveManagerAuthHeaders(),
      },
      body: JSON.stringify(payload),
    });

    if (!resp.ok) {
      const errText = await resp.text().catch(() => "");
      return { ok: false, error: `Manager HTTP ${resp.status}: ${errText}` };
    }

    const data: any = await resp.json();
    const serverHost = new URL(managerUrl).hostname;

    const ready = await waitForServerReady(targetPort, 60000, serverHost);
    if (!ready) {
      return { ok: false, error: `Server on ${serverHost}:${targetPort} non risponde dopo lo swap.` };
    }

    return {
      ok: true,
      model_id: data.model_id,
      port: targetPort,
      reused: data.reused,
    };
  } catch (err: any) {
    return { ok: false, error: `Errore chiamata Manager (${managerUrl}): ${err.message || String(err)}` };
  }
}

/**
 * Ensures the auxiliary worker (:8090 Qwen 2B) is running for RAG Mermaid, Log Condenser & Autodidatta.
 */
export async function ensureMemoryWorkerOnline(managerUrl: string = resolveManagerBaseUrl()): Promise<boolean> {
  try {
    const endpoint = `${managerUrl.replace(/\/+$/, "")}/api/memory-server`;
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...resolveManagerAuthHeaders(),
      },
      body: JSON.stringify({}),
    });
    if (!resp.ok) return false;
    const data: any = await resp.json();
    return Boolean(data?.running);
  } catch {
    return false;
  }
}

export async function waitForServerReady(
  port: number,
  timeoutMs: number = 45000,
  host: string = "127.0.0.1"
): Promise<boolean> {
  const start = Date.now();
  const url = `http://${host}:${port}/v1/models`;

  while (Date.now() - start < timeoutMs) {
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 2000);
      const r = await fetch(url, {
        method: "GET",
        headers: { "User-Agent": "SwapProbe" },
        signal: controller.signal,
      });
      clearTimeout(timer);
      if (r.ok) {
        return true;
      }
    } catch {
      // Server starting up
    }
    await new Promise((res) => setTimeout(res, 1000));
  }
  return false;
}
