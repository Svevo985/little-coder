// session-context.ts - Gestore del Contesto Iniziale e Level 1 Architecture Index

import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { StaticSessionContext } from "./types.ts";

const here = dirname(fileURLToPath(import.meta.url));
const pkgRoot = resolve(here, "..", "..", "..");
const pythonBin = process.platform === "win32" ? "python" : "python3";

export class SessionContextManager {
  private cachedContext: StaticSessionContext | null = null;
  private cwd: string;

  constructor(cwd: string = process.cwd()) {
    this.cwd = cwd;
  }

  /**
   * Genera o restituisce la Level 1 RepoMap invocando architecture_indexer.py.
   * L'output è bounded (< 2500 token) e immutabile durante l'intera sessione.
   */
  public getOrBuildArchitectureIndex(targetCwd?: string): StaticSessionContext {
    const activeCwd = targetCwd || this.cwd;
    if (this.cachedContext && this.cachedContext.isWarm) {
      return this.cachedContext;
    }

    const scriptPath = join(pkgRoot, "tools", "architecture_indexer.py");
    let mapOutput = "";

    if (existsSync(scriptPath)) {
      try {
        const res = spawnSync(pythonBin, [scriptPath, "--root", activeCwd, "--level", "1"], {
          cwd: activeCwd,
          encoding: "utf-8",
          timeout: 10000,
          maxBuffer: 2 * 1024 * 1024,
        });
        if (res.status === 0 && res.stdout?.trim()) {
          mapOutput = res.stdout.trim();
        }
      } catch {
        // Fallback gracefully se lo script non è eseguibile
      }
    }

    if (!mapOutput) {
      mapOutput = `### 🏛️ LEVEL 1 ARCHITECTURE INDEX (Fallback)\n- Root: \`${activeCwd}\`\n- Architecture index script not available.`;
    }

    const tokensEstimate = Math.ceil(mapOutput.length / 3.5);

    this.cachedContext = {
      architectureMap: mapOutput,
      isWarm: true,
      timestamp: Date.now(),
      tokensEstimate,
    };

    return this.cachedContext;
  }

  public invalidate(): void {
    this.cachedContext = null;
  }
}
