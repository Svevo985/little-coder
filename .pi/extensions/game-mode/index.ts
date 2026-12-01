import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "@sinclair/typebox";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";
import { injectionResult } from "../_shared/inject.ts";

// ── Game Development Pipeline Extension ──────────────────────────────────────
// Attiva la pipeline completa per la creazione di videogiochi 3D:
// Qwen3.8-Flash-Next -> Catalogo Asset CC0 -> Blender Headless -> glTF Transform -> Babylon.js (Vite) -> Playwright QA

const here = dirname(fileURLToPath(import.meta.url));
const pkgRoot = resolve(here, "..", "..", "..");
const gameSkillsPath = join(pkgRoot, "skills", "GAME_DEV_MASTER_SKILLS.md");
const assetCatalogScript = join(pkgRoot, "tools", "game", "asset_catalog.py");

let gameModeActive = false;
let pendingTaskDirective: string | null = null;

const GAME_KEYWORDS = [
  /\bgame\b/i,
  /\bgioco\b/i,
  /\bgaming\b/i,
  /\bbabylon\b/i,
  /\bbabylonjs\b/i,
  /\b3d\b/i,
  /\bblender\b/i,
  /\bmesh\b/i,
  /\bgltf\b/i,
  /\bglb\b/i,
  /\bkenney\b/i,
  /\bquaternius\b/i,
  /\bpolyhaven\b/i,
  /\bcanvas\b/i,
  /\bshooter\b/i,
  /\brpg\b/i,
  /\brunner\b/i,
  /\bplatformer\b/i,
];

function isGamePrompt(text: string): boolean {
  if (!text) return false;
  return GAME_KEYWORDS.some((re) => re.test(text));
}

function loadGameSkillsContent(): string {
  if (existsSync(gameSkillsPath)) {
    try {
      return readFileSync(gameSkillsPath, "utf-8").trim();
    } catch {
      return "";
    }
  }
  return "";
}

function runSubprocess(cmd: string, args: string[], cwd?: string): Promise<{ stdout: string; stderr: string; code: number }> {
  return new Promise((res) => {
    const child = spawn(cmd, args, { cwd: cwd || process.cwd(), env: process.env });
    let stdout = "";
    let stderr = "";
    child.stdout?.on("data", (d) => { stdout += d.toString(); });
    child.stderr?.on("data", (d) => { stderr += d.toString(); });
    child.on("close", (code) => {
      res({ stdout: stdout.trim(), stderr: stderr.trim(), code: code ?? 0 });
    });
    child.on("error", (err) => {
      res({ stdout: "", stderr: err.message, code: 1 });
    });
  });
}

export default function (pi: ExtensionAPI) {
  // ── Slash Command: /game ──────────────────────────────────────────────
  pi.registerCommand("game", {
    description: "Attiva la Modalità Game Development 3D (Babylon.js + Blender + glTF Transform + Playwright)",
    handler: async (args: string, ctx: any) => {
      gameModeActive = true;
      const cleanArgs = (args ?? "").trim();

      const banner = [
        "======================================================================",
        " 🎮 MODALITÀ GIOCO ATTIVA — PIPELINE 3D GAME DEV",
        "======================================================================",
        "🧠 LLM Engine       : Qwen3.8-Flash-Next (128k ctx, Reasoning 3000)",
        "🌐 Runtime 3D       : Babylon.js (TypeScript + Vite)",
        "🎨 Asset 3D CC0     : Kenney + Quaternius + Poly Haven",
        "🛠️ Mesh Processing  : Blender 4.0.2 (Headless) ➔ glTF Transform",
        "👁️ Collaudo Visuale : Playwright Browser + BrowserScreenshot",
        "📚 Skill dedicate   : skills/GAME_DEV_MASTER_SKILLS.md",
        "----------------------------------------------------------------------",
        "Tool dedicati registrati nella sessione:",
        "  • GameAssetSearch - Ricerca modelli 3D per tag/parola chiave",
        "  • BlenderGenerate - Generazione immediata di mesh procedurali GLB",
        "  • BlenderRun      - Esecuzione script Python headless in Blender",
        "  • GltfOptimize    - Compressione e ottimizzazione mesh GLB",
        "  • BrowserScreenshot - Cattura screenshot del canvas di gioco",
        "======================================================================",
      ].join("\n");

      ctx.ui?.notify?.(banner, "info");

      if (cleanArgs.length > 0) {
        pendingTaskDirective = [
          "## 🎮 DIRETTIVA DI GIOCO ATTIVA (/game)",
          `Task dell'utente: "${cleanArgs}"`,
          "Applica rigorosamente la pipeline 3D:",
          "1. Fai lo scaffolding del progetto con Vite + TypeScript e installa @babylonjs/core, @babylonjs/loaders, @babylonjs/gui.",
          "2. Cerca o genera gli asset necessari con GameAssetSearch o Blender.",
          "3. Ottimizza i file GLB con GltfOptimize.",
          "4. Implementa il codice modulare (main.ts, scene.ts, player.ts, ui.ts).",
          "5. Testa il gioco avviando Vite e verificando con BrowserNavigate + BrowserScreenshot.",
        ].join("\n");

        if ((pi as any).sendUserMessage) {
          (pi as any).sendUserMessage(cleanArgs);
        }
      }
    },
  });

  // Alias /gamemode
  pi.registerCommand("gamemode", {
    description: "Alias di /game",
    handler: async (args: string, ctx: any) => {
      const h = (pi as any).commands?.get?.("game")?.handler;
      if (h) await h(args, ctx);
    },
  });

  // ── Tool: GameAssetSearch ─────────────────────────────────────────────
  pi.registerTool({
    name: "GameAssetSearch",
    label: "GameAssetSearch",
    description: "Cerca modelli 3D gratuiti CC0 nei cataloghi di Kenney, Quaternius e Poly Haven (personaggi, armi, veicoli, natura, dungeon, sci-fi).",
    parameters: Type.Object({
      query: Type.String({ description: "Termine di ricerca in inglese (es. spaceship, character, dungeon, tree, weapon)" }),
      source: Type.Optional(Type.String({ description: "all, kenney, quaternius, polyhaven (default: all)" })),
      limit: Type.Optional(Type.Integer({ description: "Numero massimo di risultati (default: 8)" })),
    }),
    async execute(_id, { query, source, limit }) {
      const q = (query ?? "").trim();
      if (!q) return { content: [{ type: "text" as const, text: "Errore: 'query' e' richiesta." }], details: {}, isError: true };

      const s = source || "all";
      const lim = String(limit || 8);

      const res = await runSubprocess("python3", [assetCatalogScript, "search", q, "--source", s, "--limit", lim]);
      if (res.code !== 0 && !res.stdout) {
        return { content: [{ type: "text" as const, text: `Errore ricerca catalogo: ${res.stderr}` }], details: {}, isError: true };
      }

      return {
        content: [{ type: "text" as const, text: res.stdout || "Nessun asset trovato per la query specificata." }],
        details: {},
      };
    },
  });

  // ── Tool: BlenderRun ──────────────────────────────────────────────────
  pi.registerTool({
    name: "BlenderRun",
    label: "BlenderRun",
    description: "Esegue uno script Python all'interno di Blender 4.0.2 in modalita' headless (-b -P) per generare, modificare o esportare mesh GLB.",
    parameters: Type.Object({
      scriptPath: Type.String({ description: "Percorso assoluto o relativo dello script .py da eseguire in Blender" }),
      args: Type.Optional(Type.Array(Type.String(), { description: "Argomenti facoltativi da passare dopo '--'" })),
    }),
    async execute(_id, { scriptPath, args: scriptArgs }) {
      const sp = (scriptPath ?? "").trim();
      if (!sp) return { content: [{ type: "text" as const, text: "Errore: 'scriptPath' e' richiesto." }], details: {}, isError: true };

      const cmdArgs = ["-b", "-P", sp];
      if (scriptArgs && scriptArgs.length > 0) {
        cmdArgs.push("--", ...scriptArgs);
      }

      const res = await runSubprocess("blender", cmdArgs);
      const isErr = res.code !== 0;
      const output = [
        `[Blender Exit Code: ${res.code}]`,
        res.stdout ? `STDOUT:\n${res.stdout}` : "",
        res.stderr ? `STDERR:\n${res.stderr}` : "",
      ].filter(Boolean).join("\n\n");

      return {
        content: [{ type: "text" as const, text: output }],
        details: {},
        isError: isErr,
      };
    },
  });

  // ── Tool: BlenderGenerate ─────────────────────────────────────────────
  pi.registerTool({
    name: "BlenderGenerate",
    label: "BlenderGenerate",
    description: "Genera istantaneamente una mesh procedurale 3D GLB tramite Blender 4.0.2 headless (tipi disponibili: box, sphere, cylinder, capsule, plane, tree, spaceship).",
    parameters: Type.Object({
      type: Type.String({ description: "Tipo di mesh procedurale: box, sphere, cylinder, capsule, plane, tree, spaceship" }),
      output: Type.String({ description: "Percorso del file .glb in uscita (es. 'public/assets/models/custom_tree.glb')" }),
    }),
    async execute(_id, { type: ptype, output: outPath }) {
      const t = (ptype ?? "").trim().toLowerCase();
      const outp = (outPath ?? "").trim();
      if (!t || !outp) return { content: [{ type: "text" as const, text: "Errore: 'type' e 'output' sono entrambi richiesti." }], details: {}, isError: true };

      const res = await runSubprocess("python3", [assetCatalogScript, "generate", t, outp]);
      const isErr = res.code !== 0;
      return {
        content: [{ type: "text" as const, text: res.stdout || res.stderr || `Generata mesh ${t} in ${outp}` }],
        details: {},
        isError: isErr,
      };
    },
  });

  // ── Tool: GltfOptimize ────────────────────────────────────────────────
  pi.registerTool({
    name: "GltfOptimize",
    label: "GltfOptimize",
    description: "Ottimizza e comprime una mesh 3D in formato GLB/glTF tramite gltf-transform (dedup, prune, meshopt compression).",
    parameters: Type.Object({
      input: Type.String({ description: "File GLB in ingresso (es. 'public/assets/models/ship.glb')" }),
      output: Type.Optional(Type.String({ description: "File GLB in uscita (se omesso sovrascrive il file originale)" })),
    }),
    async execute(_id, { input: inPath, output: outPath }) {
      const inp = (inPath ?? "").trim();
      if (!inp) return { content: [{ type: "text" as const, text: "Errore: 'input' e' richiesto." }], details: {}, isError: true };

      const outp = outPath && outPath.trim() ? outPath.trim() : inp;
      const cmdArgs = [assetCatalogScript, "optimize", inp, outp];

      const res = await runSubprocess("python3", cmdArgs);
      const isErr = res.code !== 0;

      return {
        content: [{ type: "text" as const, text: res.stdout || res.stderr }],
        details: {},
        isError: isErr,
      };
    },
  });

  // ── Hook: before_agent_start ──────────────────────────────────────────
  pi.on("before_agent_start", async (event, ctx) => {
    const promptText = (event as any).prompt || "";
    const isGame = gameModeActive || isGamePrompt(promptText);

    if (!isGame && !pendingTaskDirective) {
      return;
    }

    const skillsContent = loadGameSkillsContent();
    const blocks: string[] = [];

    if (pendingTaskDirective) {
      blocks.push(pendingTaskDirective);
      pendingTaskDirective = null;
    }

    if (skillsContent) {
      blocks.push(
        "\n\n## 🎮 GAME DEVELOPMENT ACTIVE GUIDANCE (GAME_DEV_MASTER_SKILLS.md)",
        skillsContent
      );
    }

    const tailText = blocks.join("\n\n");
    if (!tailText) return;

    return injectionResult(
      "lc-game",
      tailText,
      (event as any).systemPrompt ?? "",
    );
  });
}
