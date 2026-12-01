// dynamic-arbitrator.ts - Arbitro del Contesto Dinamico e Knapsack Packer

import { ContextBudgetConfig, DEFAULT_BUDGET_CONFIG, InjectedContextItem } from "./types.ts";

export interface ArbitratorResult {
  content: string;
  shouldEmit: boolean;
  totalTokens: number;
  acceptedItems: string[];
}

export class DynamicContextArbitrator {
  private config: ContextBudgetConfig;
  private lastInjectedHash: string | null = null;

  constructor(config: ContextBudgetConfig = DEFAULT_BUDGET_CONFIG) {
    this.config = config;
  }

  /**
   * Confeziona i candidati di contesto in un unico payload rigidamente vincolato al budget.
   * Risolve conflitti mediante algoritmo Knapsack deterministico per priorità.
   */
  public packTurnContext(candidates: InjectedContextItem[]): ArbitratorResult {
    if (!candidates || candidates.length === 0) {
      return { content: "", shouldEmit: false, totalTokens: 0, acceptedItems: [] };
    }

    // Ordina per priorità crescente (1 vince su 2, ecc.) e secondariamente per costo token minore
    const sorted = [...candidates].sort((a, b) => {
      if (a.priority !== b.priority) return a.priority - b.priority;
      return a.tokenEstimate - b.tokenEstimate;
    });

    const accepted: InjectedContextItem[] = [];
    let usedTokens = 0;

    for (const item of sorted) {
      if (usedTokens + item.tokenEstimate <= this.config.maxDynamicTailTokens) {
        accepted.push(item);
        usedTokens += item.tokenEstimate;
      }
    }

    if (accepted.length === 0) {
      return { content: "", shouldEmit: false, totalTokens: 0, acceptedItems: [] };
    }

    // Costruzione del blocco Markdown consolidato
    const sections: string[] = ["\n<!-- CCE_TURN_CONTEXT_START -->\n## 🧭 Turn Guidance & Execution Context"];
    for (const item of accepted) {
      sections.push(item.content.trim());
    }
    sections.push("<!-- CCE_TURN_CONTEXT_END -->\n");

    const aggregatedContent = sections.join("\n\n");

    // Controllo di deduplicazione: se il blocco è identico al turno precedente, sopprimi
    if (aggregatedContent === this.lastInjectedHash) {
      return { content: "", shouldEmit: false, totalTokens: usedTokens, acceptedItems: accepted.map((i) => i.id) };
    }

    this.lastInjectedHash = aggregatedContent;
    return {
      content: aggregatedContent,
      shouldEmit: true,
      totalTokens: usedTokens,
      acceptedItems: accepted.map((i) => i.id),
    };
  }

  /**
   * Resetta lo stato di deduplicazione (es. su session_compact o cambio fase)
   */
  public resetTurnState(): void {
    this.lastInjectedHash = null;
  }

  public getLastHash(): string | null {
    return this.lastInjectedHash;
  }
}
