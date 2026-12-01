---
name: oracle-ddl-sync
topic: oracle-ddl-sync-gestim
keywords: [ddl, oracle, dba, script, collaudo, produzione, alter, table, sequence, grant, commit, stored, procedure, ddl-sync]
token_cost: 220
requires_tools: [read, write, edit, bash]
---

# Protocollo Pre-Rilascio DDL Oracle DBA 2026 (Collaudo e Produzione)

Ogni modifica a strutture database (tabelle, sequenze, vincoli, grant, viste o seed) deve conformarsi agli standard DBA INPS 2026.

## 🚨 Checklist Zero Errori DDL Oracle 19c
1. **Riga 1 Obbligatoria**: Iniziare sempre con `ALTER SESSION SET CURRENT_SCHEMA = WA04781DBA;` e qualificare ogni tabella come `WA04781DBA.<TABELLA>`.
2. **Divieto Assoluto `COMMIT;`**: La gestione della transazione è riservata al gruppo DBA. Mai inserire `COMMIT;` negli script.
3. **Veto Stored Procedure e PL/SQL per DDL**: Negli script DDL è vietato usare blocchi anonimi (`DECLARE ... BEGIN ... EXECUTE IMMEDIATE`) o stored procedure. Solo istruzioni SQL statiche ed esplicite.
4. **Ordine Dipendenze Rigido**:
   `Sequenze` -> `Tabelle (PK/CK)` -> `Foreign Key` -> `Indici` -> `Viste` -> `GRANT su Viste` (DOPO il CREATE VIEW!) -> `GRANT su Tabelle/Sequenze` -> `Sinonimi`.
5. **Deduplicazione Assoluta**: Nessun `CREATE TABLE`, `CREATE SEQUENCE` o constraint duplicato. Conteggio DEV consolidato: 126 tabelle, 57 sequenze, 1 vista.
6. **No Colonne Virtuali negli Indici**: Mai usare nomi di sistema generati automaticamente `SYS_NC...$` negli indici. Risalire alla colonna fisica reale (`ERLOG_DTA_TIMESTAMPERRORE`).
7. **Segregazione GIMMI RPDBA**: Le grant verso lo schema esterno `RPDBA` (11 tabelle anagrafiche + vista `VW_UNITA_PATRIMONIALI_INDIRIZZI`) non possono essere eseguite da `WA04781DBA`. Vanno isolate in script separato per l'owner `RPDBA`.
