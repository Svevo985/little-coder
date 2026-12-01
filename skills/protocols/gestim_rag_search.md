---
name: gestim-rag-search
topic: gestim-rag-search
keywords: [rag, requisiti, rfx, capitolato, specifiche, funzionali, dms, allegato, pmp, canone, extracanone, kpi, sla, kb]
token_cost: 200
requires_tools: [bash, read]
---

# Protocollo Knowledge Base RAG GESTIM (RFX01 - RFX10)

Per consultare requisiti funzionali, contratti di servizio e standard architetturali del progetto GESTIM, interroga la Knowledge Base SQLite locale indicizzata (`.pi/rag/project_rag.db`).

## Come Eseguire Ricerche RAG
```bash
python .agents/scripts/mcp_rag_server.py query "regole calcolo penali SLA RFX02"
```
Oppure tramite query SQLite diretta:
```bash
python -c "import sqlite3; conn = sqlite3.connect('.pi/rag/project_rag.db'); print(conn.execute('SELECT title, snippet FROM chunks WHERE text LIKE \"%PMP%\" LIMIT 5').fetchall())"
```

### Ambiti dei Requisiti Funzionali:
- **RFX01**: Piano di Manutenzione Programmata (PMP) e ciclo approvativo.
- **RFX02**: Ordini a Canone e gestione SLA.
- **RFX03**: Verifiche di conformità e campionatura (soglia 20, Allegato B).
- **RFX04**: Interventi Extra-Canone e congruità economica.
- **RFX07**: Dismissioni immobiliari e variazioni anagrafiche.
- **RFX08**: Anagrafe sedi e integrazione territoriale GIMMI.
