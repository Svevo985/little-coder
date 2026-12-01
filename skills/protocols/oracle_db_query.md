---
name: oracle-db-query
topic: oracle-db-query-gestim
keywords: [oracle, db, query, sql, select, collaudo, sviluppo, asirss_svc, asirss, tabella, tabelle, tipologiche, seed, ddl, colonna, colonne]
token_cost: 240
requires_tools: [bash, read, write, edit]
---

# Protocollo Operativo: Interrogazione Oracle DB GESTIM (ASIRSS_SVC)

> **Ambiente**: Oracle Database 19c Sviluppo (`172.19.38.86:1521/ASIRSS_SVC`)  
> **Schema**: `WA04781DBA` | **Utenza Runtime**: `WA04781APPL` / `wa04781appl`

---

## 1. Come Eseguire Query SQL su Oracle da Little Coder

Per eseguire query SQL sul database reale, usa ESCLUSIVAMENTE lo script Python JDBC già collaudato presente nel progetto:

```bash
python .agents/skills/oracle-db-query/scripts/oracle_query.py --sql "SELECT TABLE_NAME FROM ALL_TABLES WHERE OWNER = 'WA04781DBA' AND TABLE_NAME LIKE 'TB_%_CT' ORDER BY TABLE_NAME"
```

### 🚨 Regole Tassative Anti-Errore per l'LLM:
1. **VIETATO usare `python -c "..."` con virgolette complesse o codice multi-riga**:
   Su Windows la shell bash fallisce con `unexpected EOF while looking for matching '"'`.
   Se devi elaborare dati con Python, **scrivi prima un file `.py`** usando il tool `write` ed eseguilo con `python nome_script.py`.
2. **VIETATO compilare o eseguire classi Java con `javac` o driver JDBC inventati**:
   Non cercare di compilare Java. Lo script Python `oracle_query.py` gestisce già la connessione JDBC Oracle thin 100% funzionante.
3. **Controllo Colonne Reali**:
   Prima di generare script DDL o INSERT, verifica sempre i nomi effettivi delle colonne da dizionario dati:
   ```bash
   python .agents/skills/oracle-db-query/scripts/oracle_query.py --sql "SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH, NULLABLE FROM ALL_TAB_COLUMNS WHERE OWNER = 'WA04781DBA' AND TABLE_NAME = '<NOME_TABELLA>' ORDER BY COLUMN_ID"
   ```

---

## 2. Standard Seed e DDL INPS 2026

- **Standard Inserimenti Idempotenti**:
  MAI usare clausole `MERGE` con alias/subquery (fallisce con `ORA-00923`). Usa sempre la forma standard INPS:
  ```sql
  INSERT INTO WA04781DBA.<TABELLA> (COL1, COL2)
  SELECT VAL1, VAL2 FROM DUAL
  WHERE NOT EXISTS (SELECT 1 FROM WA04781DBA.<TABELLA> WHERE COL1 = VAL1);
  ```
- **Divieto Assoluto Stored Procedure per DDL**:
  Negli script SQL di schema e seed è severamente vietato creare procedure o blocchi anonimi PL/SQL (`DECLARE ... BEGIN ... EXECUTE IMMEDIATE`). Solo istruzioni SQL statiche.
- **Riga 1 Obbligatoria**:
  `ALTER SESSION SET CURRENT_SCHEMA = WA04781DBA;`
- **Zero COMMIT**:
  Non inserire mai `COMMIT;` negli script per il reparto DBA.
