// Test unitario per l'estensione browser unificata.
// Verifica la corretta registrazione di tutti i tool di navigazione e automazione,
// la validazione dei parametri, la gestione delle opzioni select e il tracking errori.

import { describe, it, expect } from "vitest";
import registerBrowserTools from "./index.ts";

describe("Browser Extension Tools Registration & Validation", () => {
  it("registra il set completo e coerente dei tool browser", () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);

    // Tool unificati + snapshot/evaluate/wait
    expect(registeredTools["BrowserNavigate"]).toBeDefined();
    expect(registeredTools["BrowserSnapshot"]).toBeDefined();
    expect(registeredTools["BrowserClick"]).toBeDefined();
    expect(registeredTools["BrowserType"]).toBeDefined();
    expect(registeredTools["BrowserSelect"]).toBeDefined();
    expect(registeredTools["BrowserScroll"]).toBeDefined();
    expect(registeredTools["BrowserExtract"]).toBeDefined();
    expect(registeredTools["BrowserEvaluate"]).toBeDefined();
    expect(registeredTools["BrowserWait"]).toBeDefined();
    expect(registeredTools["BrowserBack"]).toBeDefined();
    expect(registeredTools["BrowserScreenshot"]).toBeDefined();
    expect(registeredTools["BrowserErrors"]).toBeDefined();

    // Tool di cronologia retrocompatibile
    expect(registeredTools["BrowserHistory"]).toBeDefined();
  });

  it("BrowserNavigate valida la presenza e il protocollo dell'URL", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);
    const nav = registeredTools["BrowserNavigate"];

    const resEmpty = await nav.execute("id-nav-1", { url: "" });
    expect(resEmpty.isError).toBe(true);
    expect(resEmpty.content[0].text).toContain("url is required");

    const resInvalidProto = await nav.execute("id-nav-2", { url: "ftp://example.com" });
    expect(resInvalidProto.isError).toBe(true);
    expect(resInvalidProto.content[0].text).toContain("must start with http:// or https://");
  });

  it("BrowserClick valida la presenza di selector o role", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);
    const click = registeredTools["BrowserClick"];

    const resNoTarget = await click.execute("id-click-1", {});
    expect(resNoTarget.isError).toBe(true);
    expect(resNoTarget.content[0].text).toContain("provide either 'selector' or 'role'");
  });

  it("BrowserType valida la presenza del selettore", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);
    const typeTool = registeredTools["BrowserType"];

    const resEmptySel = await typeTool.execute("id-type-1", { selector: "", text: "hello" });
    expect(resEmptySel.isError).toBe(true);
    expect(resEmptySel.content[0].text).toContain("selector is required");
  });

  it("BrowserSelect valida la presenza del selettore e opzione", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);
    const browserSelect = registeredTools["BrowserSelect"];

    const resEmpty = await browserSelect.execute("id-1", { selector: "", value: "val1" });
    expect(resEmpty.isError).toBe(true);
    expect(resEmpty.content[0].text).toContain("selector is required");

    const resNoOpt = await browserSelect.execute("id-2", { selector: "#ruolo" });
    expect(resNoOpt.isError).toBe(true);
    expect(resNoOpt.content[0].text).toContain("provide at least one of 'value', 'label', or 'index'");
  });

  it("BrowserErrors supporta limit e clear", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);
    const errTool = registeredTools["BrowserErrors"];

    // Se non ci sono errori registrati
    const res = await errTool.execute("id-err-1", { limit: 10 });
    // Risponde con stringa zero errori se sessione inattiva o vuota
    expect(res.content[0].text).toBeDefined();
  });

  it("BrowserEvaluate valida la presenza dello script", async () => {
    const registeredTools: Record<string, any> = {};
    const mockPi: any = {
      on: () => {},
      registerTool: (toolDef: any) => {
        registeredTools[toolDef.name] = toolDef;
      },
    };

    registerBrowserTools(mockPi);
    const evalTool = registeredTools["BrowserEvaluate"];
    const resEmpty = await evalTool.execute("id-eval-1", { script: "   " });
    expect(resEmpty.isError).toBe(true);
    expect(resEmpty.content[0].text).toContain("script is required");
  });
});
