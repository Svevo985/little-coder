import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

/**
 * Sys Widget Live Extension for little-coder
 *
 * Real-time (1 second interval) telemetry widget displaying:
 * - Prefill speed (tokens/sec)
 * - Decode speed (tokens/sec)
 * - Context usage (current tokens / max context window, percentage)
 * - Inference state (Idle, Prefilling, Decoding)
 */

interface TelemetryData {
  prefillSpeed: number;
  decodeSpeed: number;
  usedTokens: number;
  maxCtx: number;
  pct: number;
  isProcessing: boolean;
  modelAlias: string;
  lastUpdated: number;
}

const cyan = (s: string) => `\x1b[36m${s}\x1b[39m`;
const honey = (s: string) => `\x1b[38;2;225;90;31m${s}\x1b[39m`;
const green = (s: string) => `\x1b[32m${s}\x1b[39m`;
const yellow = (s: string) => `\x1b[33m${s}\x1b[39m`;
const magenta = (s: string) => `\x1b[35m${s}\x1b[39m`;
const gray = (s: string) => `\x1b[90m${s}\x1b[39m`;

function resolveServerBaseUrl(): string {
  if (process.env.LITTLE_CODER_SERVER_URL) {
    return process.env.LITTLE_CODER_SERVER_URL.replace(/\/+$/, "");
  }
  if (process.env.OPENAI_BASE_URL) {
    const raw = process.env.OPENAI_BASE_URL.replace(/\/v1\/?$/, "").replace(/\/+$/, "");
    if (raw) return raw;
  }
  const host = process.env.LITTLE_CODER_SERVER_HOST || "127.0.0.1";
  const port = process.env.LITTLE_CODER_SERVER_PORT || "8081";
  return `http://${host}:${port}`;
}

export default function (pi: ExtensionAPI) {
  let timer: ReturnType<typeof setInterval> | null = null;
  let activeCtx: any = null;
  let lastRenderedLine = "";
  let cachedMaxCtx = 64000;
  let cachedModel = "LLM";
  let propsFetched = false;

  const currentData: TelemetryData = {
    prefillSpeed: 0,
    decodeSpeed: 0,
    usedTokens: 0,
    maxCtx: 64000,
    pct: 0,
    isProcessing: false,
    modelAlias: "LLM",
    lastUpdated: 0,
  };

  async function fetchProps(baseUrl: string): Promise<void> {
    try {
      const res = await fetch(`${baseUrl}/props`, {
        headers: { "User-Agent": "curl/8.5.0", Accept: "*/*", Connection: "close" },
        signal: AbortSignal.timeout(1500),
      });
      if (res.ok) {
        const data = (await res.json()) as any;
        if (data?.default_generation_settings?.n_ctx) {
          cachedMaxCtx = Number(data.default_generation_settings.n_ctx) || 64000;
        }
        if (data?.model_alias) {
          cachedModel = String(data.model_alias);
        }
        propsFetched = true;
      }
    } catch {
      // Best-effort
    }
  }

  async function updateTelemetry(): Promise<void> {
    const baseUrl = resolveServerBaseUrl();
    if (!propsFetched) {
      await fetchProps(baseUrl);
    }

    try {
      const res = await fetch(`${baseUrl}/metrics`, {
        headers: { "User-Agent": "curl/8.5.0", Accept: "*/*", Connection: "close" },
        signal: AbortSignal.timeout(900),
      });

      if (res.ok) {
        const text = await res.text();
        const mP = text.match(/llamacpp:prompt_tokens_seconds\s+([0-9.]+)/);
        const mD = text.match(/llamacpp:predicted_tokens_seconds\s+([0-9.]+)/);
        const mTok = text.match(/llamacpp:n_tokens_max\s+([0-9.]+)/);
        const mProc = text.match(/llamacpp:requests_processing\s+([0-9.]+)/);

        const prefill = mP ? parseFloat(mP[1]) : 0;
        const decode = mD ? parseFloat(mD[1]) : 0;
        const used = mTok ? parseInt(mTok[1], 10) : 0;
        const proc = mProc ? parseInt(mProc[1], 10) > 0 : false;

        currentData.prefillSpeed = prefill;
        currentData.decodeSpeed = decode;
        currentData.usedTokens = used;
        currentData.maxCtx = cachedMaxCtx;
        currentData.pct = cachedMaxCtx > 0 ? (used / cachedMaxCtx) * 100 : 0;
        currentData.isProcessing = proc;
        currentData.modelAlias = cachedModel;
        currentData.lastUpdated = Date.now();
      }
    } catch {
      // Server might be temporarily busy or offline
    }

    renderWidget();
  }

  function formatK(n: number): string {
    if (n >= 1000) {
      return `${(n / 1000).toFixed(1)}k`;
    }
    return `${n}`;
  }

  function renderWidget(): void {
    if (!activeCtx?.hasUI || !activeCtx?.ui?.setWidget) return;

    const { prefillSpeed, decodeSpeed, usedTokens, maxCtx, pct, isProcessing } = currentData;

    const prefillStr = prefillSpeed > 0 ? `${prefillSpeed.toFixed(1)} t/s` : `-- t/s`;
    const decodeStr = decodeSpeed > 0 ? `${decodeSpeed.toFixed(1)} t/s` : `-- t/s`;
    const ctxStr = `${formatK(usedTokens)}/${formatK(maxCtx)} (${pct.toFixed(1)}%)`;

    const statusColor = isProcessing ? yellow("INFERENZA") : green("PRONTO");
    const prefillColored = isProcessing && decodeSpeed === 0 ? honey(prefillStr) : cyan(prefillStr);
    const decodeColored = isProcessing && decodeSpeed > 0 ? green(decodeStr) : gray(decodeStr);
    const ctxColored = pct > 80 ? yellow(ctxStr) : magenta(ctxStr);

    // Formato compatto su singola riga per stare comodamente anche in terminali da 75-80 colonne
    // senza wrappare in belowEditor (il wrap sotto l'editor corrompe il diff-render di pi-tui).
    const maxCols = Math.max(40, (process.stdout.columns || 80) - 4);
    let rawLine = `${cyan("[Sys]")} Prefill: ${prefillColored} | Decode: ${decodeColored} | Ctx: ${ctxColored} | ${statusColor}`;
    if (rawLine.replace(/\x1b\[[0-9;]*m/g, "").length > maxCols) {
      rawLine = `${cyan("[Sys]")} P:${prefillColored} D:${decodeColored} C:${ctxColored} ${statusColor}`;
    }
    const plainLen = rawLine.replace(/\x1b\[[0-9;]*m/g, "").length;
    const line = plainLen > maxCols
      ? rawLine.replace(/\x1b\[[0-9;]*m/g, "").slice(0, maxCols - 1) + "..."
      : rawLine;
    if (line === lastRenderedLine) return;

    try {
      activeCtx.ui.setWidget("sys-widget-live", [line], { placement: "belowEditor" });
      lastRenderedLine = line;
    } catch {
      // Ignore stale-ctx during session changes
    }
  }

  pi.registerCommand("sys", {
    description: "Mostra lo stato in tempo reale di prefill, decode e contesto (Sys Widget Live)",
    handler: async (_args: string, ctx: any) => {
      await updateTelemetry();
      const { prefillSpeed, decodeSpeed, usedTokens, maxCtx, pct, isProcessing, modelAlias } = currentData;
      const report = [
        "📊 Sys Widget Live — Telemetria Server LLM",
        "-----------------------------------------",
        `Modello:  ${modelAlias}`,
        `Prefill:  ${prefillSpeed.toFixed(1)} t/s`,
        `Decode:   ${decodeSpeed.toFixed(1)} t/s`,
        `Contesto: ${usedTokens.toLocaleString()} / ${maxCtx.toLocaleString()} token (${pct.toFixed(1)}%)`,
        `Stato:    ${isProcessing ? "In elaborazione (calcolo/generazione)" : "In attesa / Pronto"}`,
        `Server:   ${resolveServerBaseUrl()}`,
      ].join("\n");
      ctx.ui?.notify?.(report, "info");
      renderWidget();
    },
  });

  pi.registerCommand("telemetry", {
    description: "Alias di /sys",
    handler: async (_args: string, ctx: any) => {
      await updateTelemetry();
      ctx.ui?.notify?.(
        `Prefill: ${currentData.prefillSpeed.toFixed(1)} t/s | Decode: ${currentData.decodeSpeed.toFixed(1)} t/s | Ctx: ${currentData.usedTokens}/${currentData.maxCtx} (${currentData.pct.toFixed(1)}%)`,
        "info",
      );
    },
  });

  pi.on("session_start", async (_event: any, ctx: any) => {
    activeCtx = ctx;
    propsFetched = false;
    lastRenderedLine = "";
    if (timer) clearInterval(timer);
    await updateTelemetry();
    // Aggiornamento al secondo (1000ms)
    timer = setInterval(() => {
      updateTelemetry().catch(() => {});
    }, 1000);
  });

  pi.on("session_shutdown", async () => {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
    if (activeCtx?.hasUI && activeCtx?.ui?.setWidget) {
      try {
        activeCtx.ui.setWidget("sys-widget-live", undefined, { placement: "belowEditor" });
      } catch {}
    }
    lastRenderedLine = "";
    activeCtx = null;
  });
}
