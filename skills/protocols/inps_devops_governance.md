---
name: inps-devops-governance
topic: inps-devops-governance
keywords: [devops, pipeline, azure, yml, yaml, build, release, variable, group]
token_cost: 160
requires_tools: [read]
---

# Regola INPS di Governance Azure DevOps: Protezione `devops/`

- **Divieto Assoluto di Modifica**: È severamente vietato creare, modificare o cancellare qualsiasi file posizionato all'interno delle cartelle `devops/` di tutti i repository GESTIM.
- Le pipeline CI/CD di Azure DevOps sono governate dal team DevOps centrale INPS. Eventuali errori di build o disallineamenti di variabili d'ambiente devono essere segnalati all'utente per apertura ticket DevOps Admin.
