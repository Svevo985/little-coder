---
name: strict-intent-review
topic: strict-intent-review
keywords: [diff, review, intent, git, rilascio, controllo, pre-rilascio, strictheck]
token_cost: 160
requires_tools: [bash]
---

# Protocollo Pre-Rilascio: Strict Intent Review & Zero Mezze Misure

Prima di completare qualsiasi task o dichiarare terminato il lavoro:
1. Esegui sempre `git status` e `git diff` sui file modificati.
2. Verifica riga per riga che ogni aggiunta o cancellazione corrisponda al 100% all'intento concordato con l'utente.
3. Se un elemento va rimosso, eliminalo radicalmente (niente type union ibride, fallback mascherati o residui storici "per prudenza").
4. **Divieto Assoluto di Commit Autonomo**: Non eseguire MAI `git commit` o `git push` senza l'esplicito ordine dell'utente.
