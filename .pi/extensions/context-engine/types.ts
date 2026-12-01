// types.ts - Tipi Fondamentali per il Centralized Context Engine (CCE)

export type AgentPhase = "PLANNER" | "DEVELOPER" | "TESTER" | "CRITIC" | "GENERAL";

export type InjectedContextCategory =
  | "recovery"    // Priorità 1: Guida al recupero di tool falliti
  | "directive"   // Priorità 2: Direttive impercle e red-gate
  | "role"        // Priorità 2: Guida alla fase/ruolo corrente
  | "tool_skill"  // Priorità 3: Card di istruzioni per tool specifici
  | "protocol";   // Priorità 4: Protocolli di dominio e algoritmi

export interface ContextBudgetConfig {
  maxStaticPromptTokens: number;      // default: 2500 (Level 1 RepoMap statico)
  maxDynamicTailTokens: number;       // default: 1200 (Total turn tail context)
  errorRecoveryBudget: number;        // default: 250
  roleGuidanceBudget: number;         // default: 350
  skillCardBudget: number;            // default: 250
  protocolKnowledgeBudget: number;    // default: 400
}

export const DEFAULT_BUDGET_CONFIG: ContextBudgetConfig = {
  maxStaticPromptTokens: 2500,
  maxDynamicTailTokens: 1200,
  errorRecoveryBudget: 250,
  roleGuidanceBudget: 350,
  skillCardBudget: 250,
  protocolKnowledgeBudget: 400,
};

export interface InjectedContextItem {
  id: string;
  category: InjectedContextCategory;
  priority: number;                   // 1 (massima) - 5 (minima)
  tokenEstimate: number;
  content: string;
}

export interface StaticSessionContext {
  architectureMap: string;
  isWarm: boolean;
  timestamp: number;
  tokensEstimate: number;
}
