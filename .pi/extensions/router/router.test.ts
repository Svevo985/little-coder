import { describe, it, expect } from "vitest";
import {
  classifyRequest,
  buildRoutingGuidance,
  ROUTE_DEFINITIONS,
  type RouteCategory
} from "./router.ts";
import {
  getActivePhase,
  setActivePhase,
  resetSessionPhaseState,
  isImplementationOrVerifyPhase,
} from "../_shared/session-phase.ts";

describe("Router Extension - Classificazione Richieste e Attivazione Ruoli", () => {
  describe("Definizione dei 4 percorsi architetturali", () => {
    it("include tutti i 4 percorsi con ruoli definiti", () => {
      const categories: RouteCategory[] = ["code_dev", "docs_gen", "analysis_audit", "quick_query"];
      for (const cat of categories) {
        const def = ROUTE_DEFINITIONS[cat];
        expect(def).toBeDefined();
        expect(def.roles.length).toBeGreaterThan(0);
        // Ogni percorso include Autodidatta al termine per il meta-apprendimento
        const lastRole = def.roles[def.roles.length - 1];
        expect(lastRole.name).toBe("Autodidatta");
      }
    });

    it("nel percorso Code Dev include la specifica completa del ruolo Tester E2E", () => {
      const codeDev = ROUTE_DEFINITIONS.code_dev;
      expect(codeDev.roles.map(r => r.name)).toEqual([
        "Planner",
        "Developer",
        "Tester",
        "Critic",
        "Autodidatta"
      ]);

      const tester = codeDev.roles.find(r => r.name === "Tester");
      expect(tester).toBeDefined();
      expect(tester?.keyResponsibilities.some(r => r.includes("RunTargetedTestsCondensed"))).toBe(true);
      expect(tester?.keyResponsibilities.some(r => r.includes("BrowserNavigate") || r.includes("headless"))).toBe(true);
      expect(tester?.keyResponsibilities.some(r => r.includes("Angular") || r.includes("Spring Boot"))).toBe(true);
    });

    it("nel percorso Docs Gen include TechnicalWriter, CodeInspector, Autodidatta", () => {
      const docsGen = ROUTE_DEFINITIONS.docs_gen;
      expect(docsGen.roles.map(r => r.name)).toEqual([
        "TechnicalWriter",
        "CodeInspector",
        "Autodidatta"
      ]);
    });

    it("nel percorso Analysis Audit include SecurityAuditor, PerformanceAnalyst, StaticAnalyzer, Autodidatta", () => {
      const audit = ROUTE_DEFINITIONS.analysis_audit;
      expect(audit.roles.map(r => r.name)).toEqual([
        "SecurityAuditor",
        "PerformanceAnalyst",
        "StaticAnalyzer",
        "Autodidatta"
      ]);
    });

    it("nel percorso Quick Query include AssistantExplainer e Autodidatta", () => {
      const query = ROUTE_DEFINITIONS.quick_query;
      expect(query.roles.map(r => r.name)).toEqual([
        "AssistantExplainer",
        "Autodidatta"
      ]);
    });
  });

  describe("classifyRequest (Classificazione Intenti Utente)", () => {
    it("classifica richieste di sviluppo, feature o bugfix in Code Dev", () => {
      const prompts = [
        "Implementa un nuovo endpoint REST /api/ordini in Spring Boot",
        "Crea un componente Angular per visualizzare la tabella utenti",
        "Correggi il bug nel calcolo del totale carrello",
        "Risolvi l'errore di compilazione nella classe UserService",
        "Refactor del metodo processPayment con modifiche chirurgiche",
        "Aggiungi un test unitario per il controller delle notifiche"
      ];

      for (const p of prompts) {
        const res = classifyRequest(p);
        expect(res.category).toBe("code_dev");
        expect(res.roles.some(r => r.name === "Tester")).toBe(true);
      }
    });

    it("classifica richieste di documentazione in Docs Gen", () => {
      const prompts = [
        "Scrivi la documentazione tecnica del microservizio ms-notifiche",
        "Aggiorna il file README.md con le istruzioni di build e avvio",
        "Genera la documentazione Javadoc per tutte le classi del package model",
        "Crea la guida operativa per il rilascio su OpenShift",
        "Documenta i contratti REST e i parametri di configurazione"
      ];

      for (const p of prompts) {
        const res = classifyRequest(p);
        expect(res.category).toBe("docs_gen");
        expect(res.roles.some(r => r.name === "TechnicalWriter")).toBe(true);
        expect(res.roles.some(r => r.name === "CodeInspector")).toBe(true);
      }
    });

    it("classifica audit di sicurezza, performance e analisi statica in Analysis Audit", () => {
      const prompts = [
        "Esegui un audit di sicurezza sul modulo di autenticazione per prevenire SQL injection",
        "Analizza le performance della query Oracle e trova il collo di bottiglia",
        "Esegui un profiling della memoria per individuare eventuali memory leak",
        "Fai una static analysis del codice per verificare conformità ai linters e code quality",
        "Verifica le vulnerabilità CVE nelle dipendenze Maven"
      ];

      for (const p of prompts) {
        const res = classifyRequest(p);
        expect(res.category).toBe("analysis_audit");
        expect(res.roles.some(r => r.name === "SecurityAuditor")).toBe(true);
        expect(res.roles.some(r => r.name === "PerformanceAnalyst")).toBe(true);
      }
    });

    it("classifica domande informative ed esplicative in Quick Query", () => {
      const prompts = [
        "Cosa fa il servizio ms-congruita?",
        "Come funziona il protocollo Trio Workflow in Little Coder?",
        "Spiegami la differenza tra @JmsListener e MessageHeaders in Spring",
        "Dove si trova il file di configurazione delle credenziali OpenShift?",
        "Qual è la porta di default del server di gioco?",
        "Ciao, chi sei?"
      ];

      for (const p of prompts) {
        const res = classifyRequest(p);
        expect(res.category).toBe("quick_query");
        expect(res.roles.some(r => r.name === "AssistantExplainer")).toBe(true);
      }
    });

    it("gestisce comandi slash espliciti come override prioritario", () => {
      expect(classifyRequest("/docs genera la documentazione").category).toBe("docs_gen");
      expect(classifyRequest("/audit controlla la sicurezza").category).toBe("analysis_audit");
      expect(classifyRequest("/code crea la classe").category).toBe("code_dev");
      expect(classifyRequest("/ask come funziona?").category).toBe("quick_query");
    });

    it("rispetta la regola di priorità per richieste ibride: modifiche al codice vincono su spiegazione", () => {
      // Se l'utente chiede di spiegare MA anche di correggere, deve andare in Code Dev
      const hybrid1 = "Spiegami il bug di autenticazione e correggi la riga errata";
      expect(classifyRequest(hybrid1).category).toBe("code_dev");

      const hybrid2 = "Analizza la sicurezza del controller e correggi la vulnerabilità";
      expect(classifyRequest(hybrid2).category).toBe("code_dev");
    });

    it("gestisce prompt vuoti o solo spazi con fallback su Quick Query", () => {
      expect(classifyRequest("").category).toBe("quick_query");
      expect(classifyRequest("   ").category).toBe("quick_query");
    });
  });

  describe("buildRoutingGuidance", () => {
    it("genera una guida markdown formattata contenente ruoli e vincoli", () => {
      const classification = classifyRequest("Implementa la feature ordini");
      const guidance = buildRoutingGuidance(classification);

      expect(guidance).toContain("ROUTER DISPATCHER: Percorso Attivato -> Code Dev");
      expect(guidance).toContain("Planner");
      expect(guidance).toContain("Developer");
      expect(guidance).toContain("Tester");
      expect(guidance).toContain("Critic");
      expect(guidance).toContain("Autodidatta");
      expect(guidance).toContain("Tester E2E & Contract Isolation");
      expect(guidance).toContain("RunTargetedTestsCondensed");
      expect(guidance).toContain("PROTOCOLLO SINGLE-SWAP TDD & BLACKBOARD");
    });

    it("gestisce la transizione di fase da PLANNER a CODER/DEVELOPER", () => {
      resetSessionPhaseState();
      expect(getActivePhase()).toBe("PLANNER");
      expect(isImplementationOrVerifyPhase()).toBe(false);

      // Passaggio al Developer (fase di implementazione dopo il Red-Gate)
      setActivePhase("CODER");
      expect(getActivePhase()).toBe("CODER");
      expect(isImplementationOrVerifyPhase()).toBe(true);

      resetSessionPhaseState();
    });

    it("genera correttamente la guida per Docs Gen", () => {
      const classification = classifyRequest("Scrivi la documentazione del progetto");
      const guidance = buildRoutingGuidance(classification);

      expect(guidance).toContain("Docs Gen");
      expect(guidance).toContain("TechnicalWriter");
      expect(guidance).toContain("CodeInspector");
      expect(guidance).toContain("Autodidatta");
    });
  });
});
