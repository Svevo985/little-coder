# Linee Guida di Progetto (Template per Little-Coder)

> **Come utilizzare questo file**:
> 1. Copia questo file nella radice del tuo repository di progetto rinominandolo in `PROJECT_GUIDELINES.md`.
> 2. Personalizza le sezioni sottostanti in base al tuo stack tecnologico, regole architetturali e requisiti di business.
> 3. Little-Coder caricherà automaticamente questo file ad ogni avvio (oppure puoi specificarlo tramite `--guidelines path/to/file.md` o selezionarlo dalla GUI).

---

## 1. Panoramica del Progetto & Obiettivi di Business
- **Nome Progetto**: [Nome Applicativo]
- **Descrizione**: [Breve sintesi dello scopo del software e del dominio applicativo]
- **Destinatari / Utenti**: [Sviluppatori interni, clienti finali, API esterne, ecc.]
- **Regole Fondamentali di Business**:
  - [Regola di business 1]
  - [Regola di business 2]

---

## 2. Stack Tecnologico & Vincoli di Ambiente
- **Linguaggi & Versioni**: [es. Python 3.12, Node.js 22 LTS, Java 21, TypeScript 5]
- **Framework & Librerie Principali**: [es. FastAPI / Spring Boot / Angular 19 / React]
- **Database / Persistenza**: [es. PostgreSQL 16 / SQLite / MongoDB]
- **Sistema Operativo Target**: [Windows / Linux / macOS / Docker]
- **Package Manager & Tool di Build**: [es. poetry, npm, pnpm, maven, gradle]

---

## 3. Convenzioni di Codifica & Architettura
- **Struttura Cartelle**:
  - `src/` o `app/`: Sorgenti applicativi
  - `tests/`: Suite di test unitari e di integrazione
  - `docs/`: Documentazione tecnica e contratti API
- **Stile & Naming**:
  - Convenzione nomi classi, funzioni, variabili e file (es. `snake_case`, `camelCase`, `PascalCase`).
- **Gestione Errori & Logging**:
  - Utilizzare logger strutturato. Non silenziare eccezioni (`try/except: pass` vietato).
- **Commenti e Documentazione**:
  - Commentare il codice spiegando sempre il *perché* architetturale di decisioni non ovvie.

---

## 4. Workflow Trio Loop (Specifiche per il Progetto)

### Ruolo Planner (Architettura & Scomposizione)
- Prima di modificare codice, analizza il requisito e descrivi:
  1. I file target da toccare o creare.
  2. Le funzioni/classi coinvolte.
  3. I criteri di accettazione verificabili.

### Ruolo Coder (Implementazione Chirurgica)
- **Modifiche mirate**: Tocca solo le righe necessarie (max 10-30 righe per blocco).
- **Integrità del codice**: Non eliminare codice o commenti non correlati al task.
- Non riscrivere file da zero: applica solo modifiche incrementali.

### Ruolo Critic (Test, Verifica & Audit)
- **Comando per lanciare i test**:
  ```bash
  # Esempio:
  # pytest tests/ -v
  # npm test
  # mvn test
  ```
- **Criteri di Accettazione per il Verdetto APPROVATO**:
  - [ ] Sintassi valida ed esecuzione test con esito verde (exit code 0).
  - [ ] Nessun warning o regressione introdotta.
  - [ ] Criteri funzionali del Planner pienamente soddisfatti.

---

## 5. Governance Git & Sicurezza
- **Nessun commit o push automatico**: L'agente mostra `git status` e `git diff` e attende conferma prima di committare.
- **Segreti & Credenziali**: Mai includere password, chiavi API o token nei file di codice (usare variabili d'ambiente o file `.env`).
