import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import * as fs from "node:fs";
import * as path from "node:path";

const IMAGE_EXT_RE = /\.(png|jpe?g|webp)$/i;
const IMAGE_PATH_RE = /(?:\/[^\s"'`<>|]+\.(?:png|jpe?g|webp)|(?:\.\/)?[a-zA-Z0-9_.\-\/]+\.(?:png|jpe?g|webp))/gi;

const VISION_SYSTEM_PROMPT =
  "Sei un analizzatore UI/CSS per sviluppatori frontend. Rispondi SOLO con JSON valido (nessun markdown, nessun testo extra). " +
  "Descrivi in modo compatto e preciso cosa vedi nello screenshot per far individuare subito al modello coder i componenti da modificare. " +
  'Schema JSON obbligatorio: {"screen_summary":"...","elements":[{"component":"...","area":"...","bgColor":"...","textColor":"...","text":"...","issues":"...|null"}],"priority_fixes":["..."]}';

export function resolveVisionEndpoint(env: NodeJS.ProcessEnv = process.env): string {
  const raw =
    env.LITTLE_CODER_VISION_URL ||
    "http://127.0.0.1:8095/v1/chat/completions";
  if (raw.endsWith("/chat/completions")) return raw;
  return raw.replace(/\/+$/, "") + "/v1/chat/completions";
}

export function modelSupportsImage(ctx: any): boolean {
  if (process.env.LITTLE_CODER_VISION_SIDECAR === "1") return false;
  const inputs = ctx?.model?.input;
  if (Array.isArray(inputs)) {
    return inputs.includes("image");
  }
  return false;
}

export function extractImagePathsFromPrompt(prompt: string, cwd: string): string[] {
  if (!prompt) return [];
  const matches = prompt.match(IMAGE_PATH_RE) || [];
  const found: string[] = [];
  const seen = new Set<string>();
  for (const raw of matches) {
    const resolved = path.isAbsolute(raw) ? raw : path.resolve(cwd, raw);
    if (seen.has(resolved)) continue;
    try {
      if (fs.existsSync(resolved) && fs.statSync(resolved).isFile()) {
        seen.add(resolved);
        found.push(resolved);
      }
    } catch {
      // Ignore unreadable paths
    }
    if (found.length >= 3) break;
  }
  return found;
}

function getMimeType(filePath: string): string {
  const ext = path.extname(filePath).toLowerCase();
  if (ext === ".jpg" || ext === ".jpeg") return "image/jpeg";
  if (ext === ".webp") return "image/webp";
  return "image/png";
}

export async function analyzeImageBuffer(
  base64Data: string,
  mimeType: string,
  userHint: string,
  endpoint: string,
): Promise<string | null> {
  const payload = {
    model: process.env.LITTLE_CODER_VISION_MODEL || "Qwen3-VL-4B-Instruct",
    temperature: 0.1,
    max_tokens: 700,
    repetition_penalty: 1.08,
    cache_prompt: false,
    messages: [
      { role: "system", content: VISION_SYSTEM_PROMPT },
      {
        role: "user",
        content: [
          {
            type: "text",
            text: userHint
              ? `Richiesta utente: ${userHint.slice(0, 400)}\nEstrai il JSON degli elementi UI, colori (sfondo/testo), testi e problemi visivi.`
              : "Estrai il JSON degli elementi UI, colori (sfondo/testo), testi e problemi visivi.",
          },
          {
            type: "image_url",
            image_url: { url: `data:${mimeType};base64,${base64Data}` },
          },
        ],
      },
    ],
  };

  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 120000);
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: ctrl.signal,
    });
    clearTimeout(timer);
    if (!resp.ok) return null;
    const data: any = await resp.json();
    const text = data?.choices?.[0]?.message?.content;
    return typeof text === "string" && text.trim() ? text.trim() : null;
  } catch {
    return null;
  }
}

export default function (pi: ExtensionAPI) {
  if (process.env.LITTLE_CODER_NO_VISION_SIDECAR === "1") return;

  // 1. Intercetta immagini citate nel prompt utente (es. /tmp/pi-clipboard-*.png)
  pi.on("before_agent_start", async (event: any, ctx: any) => {
    if (modelSupportsImage(ctx)) return;
    const prompt = String(event?.prompt || "");
    const cwd = ctx?.cwd || process.cwd();
    const imgPaths = extractImagePathsFromPrompt(prompt, cwd);
    if (imgPaths.length === 0) return;

    const endpoint = resolveVisionEndpoint();
    const blocks: string[] = [];
    for (const imgPath of imgPaths) {
      try {
        const b64 = fs.readFileSync(imgPath).toString("base64");
        const analysis = await analyzeImageBuffer(b64, getMimeType(imgPath), prompt, endpoint);
        if (analysis) {
          blocks.push(`### Immagine: ${path.basename(imgPath)}\n${analysis}`);
        }
      } catch {
        // Ignore single file read failures
      }
    }

    if (blocks.length === 0) return;
    return {
      message: {
        customType: "lc-vision-sidecar",
        content:
          "## [Vision Sidecar JSON — Qwen3-VL-4B CPU :8095]\n" +
          "Il modello principale è solo-testo: usa questo JSON estratto dallo screenshot per individuare i componenti, i colori e i testi da correggere.\n\n" +
          blocks.join("\n\n"),
        display: false,
      },
    };
  });

  // 2. Intercetta tool_result di `read` / `BrowserScreenshot` su immagini quando il modello è solo-testo
  pi.on("tool_result", async (event: any, ctx: any) => {
    if (modelSupportsImage(ctx)) return;
    const toolName = String(event?.toolName || "").toLowerCase();
    if (toolName !== "read" && toolName !== "browserscreenshot") return;

    const content = event?.content;
    const endpoint = resolveVisionEndpoint();
    let imgBase64: string | null = null;
    let imgMime = "image/png";

    if (Array.isArray(content)) {
      const imgPart = content.find((p: any) => p && p.type === "image" && typeof p.data === "string");
      if (imgPart) {
        imgBase64 = imgPart.data;
        imgMime = imgPart.mimeType || "image/png";
      }
    }

    const inputPath = String(event?.input?.path || event?.input?.file_path || "");
    if (!imgBase64 && inputPath && IMAGE_EXT_RE.test(inputPath)) {
      const resolved = path.isAbsolute(inputPath) ? inputPath : path.resolve(ctx?.cwd || process.cwd(), inputPath);
      if (fs.existsSync(resolved)) {
        imgBase64 = fs.readFileSync(resolved).toString("base64");
        imgMime = getMimeType(resolved);
      }
    }

    if (!imgBase64) return;
    const analysis = await analyzeImageBuffer(imgBase64, imgMime, "", endpoint);
    if (!analysis) return;

    // Rimuove eventuali blocchi binari `image` che il modello solo-testo non può leggere e restituisce il JSON
    const textParts = Array.isArray(content)
      ? content.filter((p: any) => p && p.type === "text")
      : [];
    return {
      content: [
        ...textParts,
        {
          type: "text",
          text: `\n[Vision Sidecar JSON — Qwen3-VL-4B CPU :8095]\n${analysis}`,
        },
      ],
    };
  });
}