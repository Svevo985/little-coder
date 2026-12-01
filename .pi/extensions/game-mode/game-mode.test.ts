import { describe, it, expect } from "vitest";
import registerGameMode from "./index.ts";

describe("Game Mode Extension Registration", () => {
  it("registra il comando /game e tutti i tool della pipeline 3D", () => {
    const registeredCommands: Record<string, any> = {};
    const registeredTools: Record<string, any> = {};
    const hooks: Record<string, any> = {};

    const mockPi: any = {
      registerCommand: (name: string, def: any) => {
        registeredCommands[name] = def;
      },
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
      on: (event: string, handler: any) => {
        hooks[event] = handler;
      },
    };

    registerGameMode(mockPi);

    // Verifica comandi
    expect(registeredCommands["game"]).toBeDefined();
    expect(registeredCommands["gamemode"]).toBeDefined();

    // Verifica tool pipeline
    expect(registeredTools["GameAssetSearch"]).toBeDefined();
    expect(registeredTools["BlenderRun"]).toBeDefined();
    expect(registeredTools["GltfOptimize"]).toBeDefined();

    // Verifica hook di iniezione
    expect(hooks["before_agent_start"]).toBeDefined();
  });

  it("GameAssetSearch richiede il parametro query", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      registerCommand: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
      on: () => {},
    };

    registerGameMode(mockPi);
    const searchTool = registeredTools["GameAssetSearch"];

    const res = await searchTool.execute("id-1", { query: "" });
    expect(res.isError).toBe(true);
    expect(res.content[0].text).toContain("Errore");
  });

  it("BlenderRun richiede il parametro scriptPath", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      registerCommand: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
      on: () => {},
    };

    registerGameMode(mockPi);
    const blenderTool = registeredTools["BlenderRun"];

    const res = await blenderTool.execute("id-2", { scriptPath: "" });
    expect(res.isError).toBe(true);
    expect(res.content[0].text).toContain("Errore");
  });

  it("GltfOptimize richiede il parametro input", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      registerCommand: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
      on: () => {},
    };

    registerGameMode(mockPi);
    const gltfTool = registeredTools["GltfOptimize"];

    const res = await gltfTool.execute("id-3", { input: "" });
    expect(res.isError).toBe(true);
    expect(res.content[0].text).toContain("Errore");
  });
});
