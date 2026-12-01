// watchdog-bridge.ts - Integrazione e Coordinamento con Context Watchdog ed Evidence Compact

import { DynamicContextArbitrator } from "./dynamic-arbitrator.ts";

export class WatchdogBridge {
  private arbitrator: DynamicContextArbitrator;

  constructor(arbitrator: DynamicContextArbitrator) {
    this.arbitrator = arbitrator;
  }

  /**
   * Gestisce l'evento post-compattazione di sessione:
   * Resetta lo stato di deduplicazione per consentire la reiniezione pulita
   * della guida di turno essenziale senza generare loop di compattazione.
   */
  public handleSessionCompact(): void {
    this.arbitrator.resetTurnState();
  }
}
