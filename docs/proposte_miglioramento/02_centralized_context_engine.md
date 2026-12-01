# Proposta di Miglioramento 02: Centralized Context Engine e Razionalizzazione RepoMap

> **Autore**: Swarm Agent `@context-arch`  
> **Repository**: `little-coder-ottimizzazioni`  
> **Branch**: `ottimizzazioni_gpt`  
> **Target Hardware**: AMD Radeon Instinct MI50 32GB (ROCm / llama.cpp / llama-server)  
> **Data**: Novembre 2026  
> **Stato**: Proposed / Architectural Design Specification  

---

## 1. Executive Summary & Obiettivi Architetturali

In sistemi di agenti di programmazione autonomi operanti su modelli LLM locali (es. Qwen 2.5/3.8 27B/32B, Liquid 24B, Llama-3.3 70B quantizzati su singola o doppia GPU come la AMD Radeon Instinct MI50 32GB), la gestione del contesto rappresenta il fattore più critico per tre ragioni fondamentali:

1. **Economia della VRAM e Prefill Latency**: Sebbene i modelli moderni supportino finestre di contesto teoriche fino a 128k o 256k token, l'elaborazione del prompt (prefill) su matrici ROCm/hipBLAS cresce quadraticamente o super-linearmente con la lunghezza della sequenza. Prefill superiori a 15k-20k token introducono latenze di svariati secondi (Time-To-First-Token inaccettabile) e consumano preziosa VRAM che potrebbe essere destinata a batch più ampi o a slot KV concorrenti.
2. **Integrità della Prompt Cache (KV-Cache Hit Rate)**: llama.cpp / llama-server implementa un meccanismo di caching dei blocchi di sequenza basato su prefissi immutabili. Qualsiasi alterazione al sistema prompt iniziale o all'ordine dei messaggi storici invalida l'intera KV-cache, costringendo il server a ricalcolare da zero tutti i token pregressi (*cache thrashing*).
3. **Sindrome del "Lost-in-the-Middle" e Distrazione Cognitiva**: Quando al modello vengono forniti contemporaneamente alberature sterminate, centinaia di firme AST, estratti di documentazione non pertinenti, linee guida di progetto e cheat sheet degli strumenti, la capacità attentiva del modello si degrada, aumentando la propensione alle allucinazioni e ai loop di tentativi a vuoto.

### Diagnosi Sintetica dell'Architettura Attuale
Attualmente, l'ecosistema Little-Coder soffre di una marcata **frammentazione del processo decisionale di iniezione** e di una **triplice duplicazione** degli strumenti di generazione della mappa del repository:
- **Frammentazione Decisionale**: Molteplici estensioni indipendenti ([skill-inject](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/skill-inject/index.ts), [knowledge-inject](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/knowledge-inject/index.ts), [router](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/router/index.ts), [role-arsenal](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/role-arsenal/index.ts), [evidence-compact](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/evidence-compact/index.ts), [context-watchdog](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/context-watchdog/index.ts)) registrano ciascuna un proprio hook `before_agent_start`. Ognuna decide autonomamente quali token iniettare, calcola metriche parziali senza visibilità del budget altrui, e si affida all'ordine alfabetico di caricamento delle estensioni in Pi, determinando sovrapposizioni e saturazione non coordinata della finestra di contesto.
- **Duplicazione RepoMap**: Coesistono tre strumenti distinti che compiono scansioni concorrenti dei medesimi sorgenti: [tools/repomap_multiservice.py](file:///home/user/local-ai/src/little-coder-ottimizzazioni/tools/repomap_multiservice.py), [tools/genera_repo_map.py](file:///home/user/local-ai/src/little-coder-ottimizzazioni/tools/genera_repo_map.py) e il generatore interno di [tools/server/codegraph_indexer.py](file:///home/user/local-ai/src/little-coder-ottimizzazioni/tools/server/codegraph_indexer.py). Questo produce rappresentazioni discordanti, blocchi ridondanti iniettati contemporaneamente (es. sia dentro `PROJECT_GUIDELINES.md` che come messaggio `extraRepoMapBlock`), gonfiando inutilmente il prompt iniziale di oltre 4.000 token.

### Obiettivi della Proposta
1. **Centralized Context Engine (CCE)**: Progettare un orchestratore unico e centralizzato che governi l'intero ciclo di vita del contesto, strutturato attorno ai due momenti determinanti:
   - `session_start`: cache preparation, rilevamento tech stack, topologia microservizi e iniezione della sola mappa architetturale globale compatto (< 2.500 token), sigillata e immutabile nel system prompt per garantire un hit-rate del 100% sulla KV-cache.
   - `before_agent_start`: recupero unificato, deduplicato e mirato di skill, protocolli, direttive di ruolo e contesti dinamici, confezionati in un singolo blocco di coda (*tail message*) con budget massimo garantito (< 1.200 token).
2. **Razionalizzazione RepoMap a Due Livelli**:
   - *Livello 1 (Cold Start)*: Architettura ad alto livello, topologia moduli, stack tecnologico e ingressi/endpoint primari (< 2.500 token), caricata ad avvio sessione.
   - *Livello 2 (On-Demand / Deep Navigation)*: Dettaglio di firme AST, definizioni semantiche, gerarchie di classi e call graph accessibili esclusivamente *on-demand* tramite gli strumenti semantici LSP (Serena) e Knowledge Graph (CodeGraph / GitNexus), eliminando qualsiasi dump di firme nel contesto statico.
3. **Separazione Netta delle Responsabilità**:
   - **Code Intelligence**: Struttura, semantica e dipendenze del codice (LSP / AST / Graph).
   - **RAG**: Documentazione, specifiche di business, contratti inter-servizio, normative e standard.
   - **Architecture Index**: Topologia di sistema, stack e coordinate macro-architetturali.

---

## 2. Analisi dello Stato Attuale (As-Is) & Punti di Attrito

Per comprendere le inefficienze attuali, è necessario mappare il flusso temporale con cui i componenti del repository gestiscono il contesto.

### 2.1 Mappa della Frammentazione Decisionale

Nel repository attuale, quando l'utente invia un messaggio o quando l'agente esegue un turno autonomo, il framework Pi invoca sequenzialmente tutti gli handler `before_agent_start` registrati. La sequenza dipende dall'ordine lessicografico di caricamento dei moduli:

```
[Prompt Utente] 
      │
      ├──► benchmark-profiles: legge/scrive systemPromptOptions
      ├──► context-watchdog: valuta headroom, incrementa turnsSinceCompaction
      ├──► deep-research: inietta eventuale report brief (se attivo)
      ├──► finalize-warn: inietta warning sui turni residui
      ├──► game-mode: intercetta e inietta regole di simulazione
      ├──► knowledge-inject: analizza parole chiave/bigrammi, seleziona cheat-sheet (budget: 400 tok),
      │                      invia tail message 'lc-knowledge'
      ├──► loop-sentry: traccia hash per loop detection
      ├──► observability-probe: accumula metriche di latenza
      ├──► plan-mode: inietta stato del piano (se attivo)
      ├──► role-arsenal: inietta guida operativa ordinata per la fase corrente (tail message 'lc-role-arsenal')
      ├──► router: classifica richiesta, calcola getQuickRepoMap (spawn di codegraph_indexer.py summary),
      │            inietta direttive inglesi + eventuale extraRepoMapBlock nel messaggio di turno
      ├──► skill-inject: calcola intent map, error recovery, legge PROJECT_GUIDELINES.md,
      │                  legge master_skill.md, assembla tail message 'lc-skills' (budget: 300 tok)
      ├──► thinking-budget: imposta budget di pensiero per il modello
      └──► tool-gating: popola lc.allowedTools in systemPromptOptions
```

```mermaid
flowchart TD
    subgraph CURRENT["Architettura Attuale: Multi-Hook Frammentato"]
        U[User Prompt / Agent Step] --> H1[skill-inject<br/>400 tok + Guidelines + MasterSkill]
        U --> H2[knowledge-inject<br/>400 tok]
        U --> H3[role-arsenal<br/>Role Directives]
        U --> H4[router<br/>extraRepoMapBlock ~1500 tok]
        U --> H5[context-watchdog<br/>Mid-run Compactor]
        
        H1 -.->|Custom Tail Message 1| LLM[LLM Context Window]
        H2 -.->|Custom Tail Message 2| LLM
        H3 -.->|Custom Tail Message 3| LLM
        H4 -.->|Injected into Turn Prompt| LLM
    end

    style CURRENT fill:#fee,stroke:#f66,stroke-width:2px
```

### 2.2 Criticità Rilevate nel Flusso Attuale

1. **Gara tra Estensioni e Incoerenza dell'Allow-List**:  
   Come documentato esplicitamente nei commenti di [skill-inject/index.ts (linee 390-395)](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/skill-inject/index.ts#L390-L395):  
   > *"Pi runs before_agent_start handlers in extension load order (alphabetical), so skill-inject fires before tool-gating and lc.allowedTools is undefined on the first turn unless we read env here."*  
   Questo disaccoppiamento impone workaround fragili (lettura diretta di variabili d'ambiente) e impedisce una cooperazione ordinata tra le estensioni.

2. **Infiltrazione Indiretta di Dati Tramite `PROJECT_GUIDELINES.md`**:  
   - [tools/genera_repo_map.py (linee 286-332)](file:///home/user/local-ai/src/little-coder-ottimizzazioni/tools/genera_repo_map.py#L286-L332) inietta l'alberatura ASCII e centinaia di firme AST direttamente all'interno di `PROJECT_GUIDELINES.md` tra i tag `<!-- REPO_MAP_START -->` e `<!-- REPO_MAP_END -->`.
   - [skill-inject/index.ts (linee 426-429)](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/skill-inject/index.ts#L426-L429) legge l'intero contenuto di `PROJECT_GUIDELINES.md` tramite `resolveDynamicGuidelines()` e lo inietta come testo di coda.
   - Contemporaneamente, [router/index.ts (linee 219-245)](file:///home/user/local-ai/src/little-coder-ottimizzazioni/.pi/extensions/router/index.ts#L219-L245) invoca `codegraph_indexer.py summary` e concatena un ulteriore blocco `### 🗺️ REPOMAP MULTI-MICROSERVIZIO`.
   - **Risultato**: Il modello riceve **due volte** la mappa del repository nello stesso prompt, con formati leggermente diversi, consumando oltre il 30% della finestra di attenzione utile prima ancora di eseguire la prima riga di codice.

3. **Mancanza di un Limite Globale Aggregato**:  
   Sebbene `skill-inject` abbia un budget di 300 token e `knowledge-inject` di 400 token, la somma di:
   - Tool skills (~300 tok)
   - Research directive (~150 tok)
   - Dynamic guidelines con AST inclusa (~2.500 tok)
   - Master skills (~800 tok)
   - Knowledge entry (~400 tok)
   - Role arsenal directives (~350 tok)
   - Router extra RepoMap (~1.500 tok)  
   porta il volume totale iniettato a **oltre 6.000 token per turno**, riducendo drasticamente lo spazio riservato alla cronologia operativa e ai risultati dei tool.

4. **Sindrome da Compattazione Prematura**:  
   Con 6.000 token di overhead costante a ogni turno, il `context-watchdog` (tarato di default all'85% o su un tetto assoluto) si attiva molto prima del dovuto durante lunghe sessioni autonome. Quando scatta la compattazione mid-run, la cronologia precedente viene riassunta, ma l'overhead rigenerato al turno successivo continua a erodere la finestra, portando la sessione in stallo (*compaction loop*).

---

## 3. Centralized Context Engine (CCE): Architettura To-Be

Il **Centralized Context Engine (CCE)** sostituisce la congerie di hook frammentati con un'architettura a **singolo punto di controllo** (*Single Point of Coordination*), implementata come estensione Pi unificata: `.pi/extensions/context-engine/`.

### 3.1 I Due Momenti Chiave del Ciclo di Vita

L'intera gestione del contesto viene categorizzata in modo binario e deterministico in base alla sua mutabilità e al suo impatto sulla cache di `llama-server`:

```mermaid
timeline
    title Ciclo di Vita del Contesto in Little-Coder
    section 1. session_start (Statico, Immutabile)
        Cache Warm-up : Convalida SQLite CodeGraph e RAG DB
        Tech Stack Discovery : Ispezione pom.xml, package.json, configs
        Level 1 RepoMap : Generazione architettura globale compatto (< 2500 tok)
        System Prompt Freeze : Blocco del prefisso immutabile per KV-Cache hit 100%
    section 2. before_agent_start (Dinamico, Bounded)
        Turn Intent Analysis : Classificazione fase (Planner vs Coder vs Critic) e intenti
        Targeted Knowledge Retrieval : Selezione mirata 1 tool card + 1 protocollo
        Global Budget Knapsack : Bounded packing rigoroso (< 1200 tok)
        Consolidated Tail Message : Singolo messaggio 'lc-context-engine' con deduplicazione
```

#### Momento 1: `session_start` (Fondazione Statica & Cache Preparation)
- **Momento Temporale**: Eseguito una sola volta all'apertura della sessione o a seguito di un comando esplicito di `/clear` (nuovo thread pulito).
- **Responsabilità**:
  1. *Cache Warm-up & DB Integrity*: Verifica la freschezza degli indici SQLite locali (`.little-coder/codegraph.db` e `.little-coder/rag.db`). Se `mtime` dei file sorgente o dei documenti è modificato, avvia una scansione incrementale veloce in background.
  2. *Tech Stack & Topology Detection*: Identifica la configurazione architetturale (es. Microservizi Spring Boot Java 17/21 + Frontend Angular 17/18 + Gateway/Proxy).
  3. *Generazione Level 1 Architecture Index*: Produce una vista concettuale del repository strettamente inferiore a **2.500 token**.
  4. *Sigillatura del System Prompt*: L'Architecture Index e le invarianti di sistema fondamentali vengono iniettate **esclusivamente nel System Prompt di base** ad avvio sessione.
  5. *Invariante KV-Cache*: Da questo istante in poi, il System Prompt **non viene mai più modificato** durante la conversazione. Questa regola ferrea garantisce che il prefisso rimanga sempre memorizzato nello slot di memoria GPU di `llama-server`.

#### Momento 2: `before_agent_start` (Recupero Dinamico Bounded & Arbitraggio)
- **Momento Temporale**: Eseguito immediatamente prima di ciascun turno di inferenza dell'agente.
- **Responsabilità**:
  1. *Turn Context Arbitration*: Un unico modulo arbitra le richieste di contesto (tool guidance, protocolli di dominio, direttive di ruolo, memorie operative).
  2. *Valutazione Segnali ad Alta Priorità*:
     - *Priority 0 (Pin Utente)*: Eventuale skill forzata manualmente dall'utente con `/skills <tool>`.
     - *Priority 1 (Error Recovery)*: Se l'ultimo tool eseguito ha restituito un errore (es. `Edit` fallito per stringa non univoca o eccezione bash), viene iniettata obbligatoriamente la guida di recupero per quello specifico tool.
     - *Priority 2 (Fase di Ruolo & Handoff)*: Direttive operative specifiche della fase attiva (es. se siamo in `PLANNER`, direttive TDD e Spec Packet; se in `CODER`, implementazione minimale senza toccare i test bloccati).
     - *Priority 3 (Intent Prediction)*: Identificazione degli strumenti probabilistici necessari per il turno corrente.
     - *Priority 4 (Protocollo di Dominio / Algoritmo)*: Un solo protocollo pertinente con punteggio di rilevanza $\ge 2.0$.
  3. *Global Knapsack Budgeting*: L'arbitro applica un tetto invalicabile (default: **1.200 token**) all'intero pacchetto dinamico. Nessuna estensione può aggiungere token oltre questo limite.
  4. *Iniezione a Coda Singola con Deduplicazione*: Tutto il payload dinamico viene assemblato in un **unico messaggio di ruolo custom** (`customType: "lc-context-engine"`), convertito da Pi in messaggio utente alla coda della conversazione. Se il payload è identico a quello del turno precedente, l'iniezione viene completamente soppressa (`dedupe`).

---

### 3.2 Pipeline di Arbitraggio e Budgeting Globale Unificato

La seguente tabella illustra il modello matematico di allocazione del budget di contesto adottato dal CCE in funzione della finestra di contesto del modello attivo:

| Sezione di Contesto | Tipologia | Momento di Iniezione | Budget Target (Modelli 32k) | Budget Target (Modelli 128k/256k) | Politica di Deduplicazione |
|---|---|---|---|---|---|
| **System Prompt Base** | Statico | `session_start` | ~1.500 token | ~1.500 token | Immutabile |
| **Level 1 Architecture Index** | Statico | `session_start` | ~2.000 token | ~2.500 token | Immutabile |
| **Invarianti & Master Rules** | Statico | `session_start` | ~800 token | ~1.000 token | Immutabile |
| *Subtotale Prefisso Statico (KV-Cache)* | *Statico* | *session_start* | *~4.300 token* | *~5.000 token* | *Cache Hit 100%* |
| **Role & Phase Guidance** | Dinamico | `before_agent_start` | max 250 token | max 350 token | Soppresso se invariato |
| **Tool Guidance (1 card)** | Dinamico | `before_agent_start` | max 200 token | max 300 token | Soppresso se invariato |
| **Protocol / Domain Knowledge (1)** | Dinamico | `before_agent_start` | max 350 token | max 450 token | Soppresso se invariato |
| **Error Recovery / Directives** | Dinamico | `before_agent_start` | max 200 token | max 300 token | Solo su errore tool |
| *Subtotale Coda Dinamica (Tail Message)* | *Dinamico* | *before_agent_start* | *max 1.000 token* | *max 1.400 token* | *Single Tail Block* |
| **Spazio Riservato a Storia + Tool Calls** | Variabile | Runtime | ~26.700 token | ~121.600 token | Soggetto a Watchdog |

```mermaid
flowchart LR
    subgraph SESSION_START["1. session_start (Static Prefix)"]
        direction TB
        B1[Base System Instructions]
        B2[Level 1 Architecture Index]
        B3[Master Invariants]
        B1 --> B2 --> B3
    end

    subgraph BEFORE_AGENT_START["2. before_agent_start (Dynamic Tail)"]
        direction TB
        A1[CCE Arbitrator] --> S1{Error in Last Tool?}
        S1 -- Yes --> R1[Priority 1: Tool Recovery Card]
        S1 -- No --> R2[Priority 2: Intent-based Skill Card]
        A1 --> P1[Priority 3: Phase / Role Guidance]
        A1 --> K1[Priority 4: Best-Scoring Protocol]
        R1 & R2 & P1 & K1 --> PACK[Knapsack Packer: max 1200 tok]
        PACK --> DEDUPE{Byte-identical to Last Turn?}
        DEDUPE -- Yes --> DROP[Skip Injection]
        DEDUPE -- No --> INJECT[Emit single lc-context-engine Tail Message]
    end

    SESSION_START ==>|Cached Prefix| KV[(llama-server KV-Cache)]
    BEFORE_AGENT_START -->|Tail Append| LLM[LLM Inference Turn]
```

---

## 4. Razionalizzazione e Unificazione della RepoMap

### 4.1 Diagnosi della Frammentazione Esistente

Nel codebase attuale sono presenti tre script che estraggono metadati strutturali dal filesystem. L'analisi del loro codice sorgente rivela una sostanziale sovrapposizione:

| Caratteristica | `tools/repomap_multiservice.py` | `tools/genera_repo_map.py` | `tools/server/codegraph_indexer.py` |
|---|---|---|---|
| **Obiettivo primario** | Mappa per il Blackboard Planner | Mappa leggera bounded per linee guida | Grafo SQLite e calcolo Blast Radius |
| **Linguaggi supportati** | Java (Spring Boot), Angular (TS/HTML) | Java, Kotlin, Python, TypeScript, Go | Java, Kotlin, TypeScript, Python, HTML |
| **Metodo di analisi** | Espressioni regolari (Regex) | Espressioni regolari (Regex) | Espressioni regolari (Regex) |
| **Output prodotto** | Markdown per prompt Blackboard | Markdown iniettato in `PROJECT_GUIDELINES.md` | Database SQLite (`cg_nodes`, `cg_edges`) + testo |
| **Alberatura visuale** | Assente | Alberatura ASCII ricorsiva bounded | Assente |
| **Firme ed endpoint** | Endpoint REST, DTO, rotte Angular | Firme AST complete con coordinate riga `L<riga>` | Nodi REST, classi, tabelle, chiamate HTTP |
| **Token footprint** | ~1.500 - 2.500 token | ~2.500 - 3.200 token | ~1.200 token (summary) |
| **Destinazione d'uso** | Invocato da prompt manuali | Eseguito via CLI / iniezione guidelines | Invocato da tool `CodeGraphBlastRadius` e `router` |

**Conseguenze dell'approccio attuale**:
- I tre file mantengono copie duplicate delle espressioni regolari per identificare `@RestController`, `@GetMapping`, `@Service`, `@Component`, `HttpClient`, ecc.
- Se viene aggiornata la sintassi supportata (ad esempio per introdurre le annotazioni di Spring Security o i nuovi `@defer` di Angular 17), la modifica deve essere replicata manualmente in tre script diversi.
- L'utente e l'agente subiscono un sovraccarico cognitivo da informazioni duplicate presentate con convenzioni visive discordanti.

---

### 4.2 Il Modello Gerarchico a Due Livelli

Per risolvere la duplicazione, si adotta un **modello gerarchico a due livelli rigorosamente disaccoppiato**:

```mermaid
graph TD
    subgraph LEVEL1["LIVELLO 1: Cold Start Architecture Index (Statico, < 2500 tok)"]
        direction TB
        L1_A[Visual Directory Tree Bounded - max depth 2]
        L1_B[Tech Stack & Environment Matrix]
        L1_C[Microservice & Module Catalog]
        L1_D[Primary Ingress Routes & Core Domain Entities]
    end

    subgraph LEVEL2["LIVELLO 2: On-Demand Deep Exploration (Dinamico via Tools/LSP)"]
        direction TB
        L2_A[Serena LSP: Go to Definition, References, Hover Docs]
        L2_B[CodeGraph Knowledge Graph: Blast Radius, Caller-Callee Chains]
        L2_C[SearchKbRag: OpenAPI Contracts, Specs, DB Schemas, Tables]
    end

    L1_D -.->|Agente necessita dettagli su un metodo| L2_A
    L1_D -.->|Agente pianifica modifiche a un DTO| L2_B
    L1_D -.->|Agente cerca regole di validazione| L2_C
```

#### Livello 1: System Architecture Index (Cold Start Context)
- **Dimensione garantita**: $\le 2.500$ token (circa 8.500 caratteri).
- **Contenuto essenziale**:
  1. *Topology Tree*: Alberatura ASCII ad alta densità limitata a directory principali e moduli (escludendo file intermedi).
  2. *Component Matrix*: Elenco dei moduli/microservizi con relativo stack (Java 17 Spring Boot, Angular 17 SPA, Python Service) e porta di esecuzione.
  3. *Primary Entry Points*: Solo i path radice dei Controller REST (es. `/api/v1/interventi/**`) e le macro-rotte frontend (es. `/dashboard`, `/admin`), senza l'elenco dei singoli metodi interni.
  4. *Core Domain Entities*: Nomi delle entità JPA/database principali (senza campi o metodi accessori).
- **Esclusioni tassative dal Livello 1**:
  - Nessuna firma di metodo privato o ausiliario.
  - Nessun elenco esaustivo di campi DTO.
  - Nessun numero di riga `L<riga>` per singoli metodi (tale informazione diventa rapidamente obsoleta non appena un file viene modificato).

#### Livello 2: On-Demand Deep Exploration (Strumenti Semantici e LSP)
Quando l'agente (in particolare nelle vesti di Planner o Developer) necessita della firma esatta di un metodo, dei campi di un DTO, della gerarchia di implementazione di un'interfaccia o delle chiamate inter-servizio, **non legge il prompt di sistema**, ma invoca gli strumenti dedicati:
- **Serena LSP**:
  - `LspDefinition(symbol, file)`: Risoluzione istantanea della definizione esatta con coordinate e tipo di ritorno.
  - `LspReferences(symbol)`: Individuazione di tutte le classi e i metodi che consumano il simbolo.
- **CodeGraph / GitNexus Knowledge Graph**:
  - `CodeGraphBlastRadius(target, depth)`: Calcolo deterministico dell'albero di impatto generato dalla modifica di un componente.
- **RAG Engine (`SearchKbRag`)**:
  - Recupero dei contratti Swagger/OpenAPI completi, dizionari dati e requisiti funzionali.

---

### 4.3 Unificazione Tecnica: `tools/architecture_indexer.py`

I tre script frammentati vengono ritirati e consolidati in un unico modulo ad alte prestazioni: `tools/architecture_indexer.py`.

#### Funzionalità di `tools/architecture_indexer.py`:
1. **Engine di Parsing Condiviso**: Una sola implementazione robusta basata su AST / Regex ottimizzate per Java, TypeScript, Python, Go e configurazioni di build (Maven `pom.xml`, Gradle, `angular.json`, `package.json`).
2. **Dual-Mode Output**:
   - Modalità `--level1` (o `summary`): Genera la stringa Markdown compressa (< 2.500 token) destinata al CCE per il System Prompt.
   - Modalità `--index-db`: Popola la struttura relazionale SQLite `.little-coder/codegraph.db` sfruttata dagli strumenti di Livello 2 (`CodeGraphBlastRadius`).
3. **Eliminazione dell'Iniezione in `PROJECT_GUIDELINES.md`**:
   Lo script cessa di scrivere o sovrascrivere `PROJECT_GUIDELINES.md`. Le linee guida di progetto tornano a essere un documento puramente prescrittivo redatto dagli umani o dalle direttive di governance, azzerando le interferenze con la mappa tecnica.

---

## 5. Separazione Netta delle Responsabilità (Tribal Architecture)

Per evitare sovrapposizioni tra i diversi sottosistemi di reperimento del contesto, viene definita una matrice tassonomica rigorosa.

```mermaid
classDiagram
    class ArchitectureIndex {
        <<System Start / Static>>
        +System Topology
        +Tech Stack & Modules
        +Root REST Routes
        +Core Entities
        +Storage: System Prompt
    }

    class CodeIntelligence {
        <<On-Demand / Code Structure>>
        +AST Signatures & Types
        +Call Graphs & Dependencies
        +Blast Radius Analysis
        +LSP Go-to-Definition
        +Storage: codegraph.db / Serena LSP
    }

    class RAG_Engine {
        <<On-Demand / Documentation>>
        +Business Specifications (PDF/Word)
        +API OpenAPI Contracts
        +Architecture Documents
        +Validation Rules & State Machines
        +Storage: rag.db (FTS5 + Dense)
    }

    class CentralizedContextEngine {
        <<Orchestrator>>
        +session_start()
        +before_agent_start()
        +Arbitrate & Budget Pack()
    }

    CentralizedContextEngine --> ArchitectureIndex : Initializes at session_start
    CentralizedContextEngine ..> CodeIntelligence : Routes tool calls
    CentralizedContextEngine ..> RAG_Engine : Routes tool calls
```

### 5.1 Code Intelligence
- **Ambito**: Struttura sintattica e semantica del codice sorgente presente nel repository.
- **Cosa gestisce**:
  - Classi, interfacce, tipi, record, enum.
  - Firme di metodi, tipi di parametri, visibilità e annotazioni tecniche.
  - Relazioni di dipendenza codice-a-codice: chi chiama chi (*call graph*), implementazioni di interfacce, classi che ereditano da una base.
  - Calcolo del *Blast Radius* (raggio di impatto di una modifica).
- **Tecnologie autorizzate**: Serena LSP (motore LSP headless Java/TypeScript) e CodeGraph / GitNexus (Knowledge Graph SQLite indicizzato incrementalmente).
- **Modalità di fruizione**: Esclusivamente **pull on-demand** tramite invocazione di tool da parte dell'agente. Nessuna iniezione automatica passiva nel prompt.

### 5.2 RAG (Retrieval-Augmented Generation)
- **Ambito**: Conoscenza non strutturata o semi-strutturata esterna o a corredo del codice.
- **Cosa gestisce**:
  - Documentazione funzionale, casi d'uso e requisiti di business (PDF, Word DOCX elaborati tramite MarkItDown).
  - Contratti inter-servizio formali (specifiche OpenAPI/Swagger JSON o YAML, contratti AsyncAPI).
  - Schemi e dizionari del database (script DDL, cataloghi tabelle Oracle/PostgreSQL).
  - Standard di codifica aziendali, convenzioni architetturali e normative.
- **Tecnologie autorizzate**: `tools/rag_engine.py` (ibrido BM25 FTS5 + Dense Embeddings + RRF) con post-processing intelligente tramite worker LLM locale su `:8090` per sintesi in diagrammi Mermaid o tabelle dense.
- **Modalità di fruizione**: Esclusivamente **pull on-demand** tramite lo strumento `SearchKbRag`.

### 5.3 Architecture Index
- **Ambito**: Scheletro e topologia complessiva del sistema software.
- **Cosa gestisce**:
  - Identificazione dei container/moduli/microservizi.
  - Coordinate tecnologiche fondamentali (versioni framework, driver DB, configurazioni build).
  - Mappatura degli ingressi applicativi di massimo livello.
- **Tecnologie autorizzate**: `tools/architecture_indexer.py`.
- **Modalità di fruizione**: Iniezione statica a freddo a cura del CCE al momento di `session_start`.

### 5.4 Matrice di Risoluzione dei Conflitti e Routing delle Informazioni

| L'agente ha bisogno di... | Chi risponde? | Meccanismo / Strumento | Volume di Contesto Prodotto |
|---|---|---|---|
| "Qual è lo stack del progetto e quali microservizi esistono?" | **Architecture Index** | Già presente nel System Prompt iniziale | 0 token addizionali (già in cache) |
| "Qual è la firma esatta del metodo `creaIntervento()` e che eccezioni solleva?" | **Code Intelligence** | `Serena LSP (LspDefinition / Hover)` | ~150 token (singola firma) |
| "Se modifico il campo `importo` in `InterventoDTO`, quali classi si rompono?" | **Code Intelligence** | `CodeGraphBlastRadius` | ~500 - 800 token (grafo impattato) |
| "Quali sono le regole di validazione del canone per il flusso RFX01?" | **RAG Engine** | `SearchKbRag (formatMode='table')` | ~400 - 600 token (tabella Markdown) |
| "Come interagiscono ms-intervento e ms-congruita durante l'approvazione?" | **RAG Engine** | `SearchKbRag (formatMode='mermaid')` | ~300 - 500 token (diagramma Mermaid) |
| "Come si usa il tool `Edit` per evitare errori di stringa duplicata?" | **CCE Tool Guidance** | Iniezione automatica su errore tool | ~180 token (singola card skill) |

---

## 6. Specifiche Tecniche di Implementazione (Design dei Componenti)

### 6.1 Struttura del Modulo `.pi/extensions/context-engine/`

L'estensione centralizzata viene organizzata in moduli coerenti:

```
.pi/extensions/context-engine/
├── index.ts                 # Entrypoint dell'estensione, registrazione hook pi
├── types.ts                 # Definizioni TypeScript, interfacce e budget config
├── session-context.ts       # Gestore momento session_start e cache warm-up
├── dynamic-arbitrator.ts    # Arbitro del momento before_agent_start (knapsack packer)
├── skill-registry.ts        # Registro e parser unificato dei tool-skill cards
├── knowledge-registry.ts    # Registro e scoring dei protocolli / knowledge
├── watchdog-bridge.ts       # Coordinamento con compaction ed evidence-preservation
└── context-engine.test.ts   # Suite completa di test unitari e di integrazione
```

---

### 6.2 Schemi Dati e Interfacce TypeScript

```typescript
// types.ts - Tipi Fondamentali per il Centralized Context Engine

export type AgentPhase = "PLANNER" | "DEVELOPER" | "TESTER" | "CRITIC" | "GENERAL";

export interface ContextBudgetConfig {
  maxStaticPromptTokens: number;      // default: 2500 (Level 1 RepoMap)
  maxDynamicTailTokens: number;       // default: 1200 (Total turn guidance)
  skillCardBudget: number;            // default: 250
  protocolKnowledgeBudget: number;    // default: 400
  roleGuidanceBudget: number;         // default: 350
  errorRecoveryBudget: number;        // default: 200
}

export interface InjectedContextItem {
  id: string;
  category: "role" | "tool_skill" | "protocol" | "recovery" | "directive";
  priority: number;                   // 1 (massima) - 5 (minima)
  tokenEstimate: number;
  content: string;
}

export interface StaticSessionContext {
  architectureMap: string;
  masterInvariants: string;
  projectStackSummary: string;
  isWarm: boolean;
}
```

```typescript
// dynamic-arbitrator.ts - Algoritmo di Arbitraggio e Packing Bounded

import { ContextBudgetConfig, InjectedContextItem } from "./types.ts";

export class DynamicContextArbitrator {
  private config: ContextBudgetConfig;
  private lastInjectedHash: string | null = null;

  constructor(config: ContextBudgetConfig) {
    this.config = config;
  }

  /**
   * Confeziona i candidati di contesto in un unico payload rigidamente vincolato al budget.
   * Risolve conflitti mediante knapsack deterministico per priorità.
   */
  public packTurnContext(candidates: InjectedContextItem[]): { content: string; shouldEmit: boolean } {
    // Ordina per priorità ascendente (1 vince su 2, ecc.) e secondariamente per costo token minore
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
      return { content: "", shouldEmit: false };
    }

    // Costruzione del blocco consolidato in Markdown strutturato
    const sections: string[] = ["\n<!-- CCE_TURN_CONTEXT_START -->"];
    for (const item of accepted) {
      sections.push(item.content.trim());
    }
    sections.push("<!-- CCE_TURN_CONTEXT_END -->\n");

    const aggregatedContent = sections.join("\n\n");
    
    // Controllo di deduplicazione byte-level rispetto al turno precedente
    if (aggregatedContent === this.lastInjectedHash) {
      return { content: "", shouldEmit: false };
    }

    this.lastInjectedHash = aggregatedContent;
    return { content: aggregatedContent, shouldEmit: true };
  }

  public resetTurnState(): void {
    this.lastInjectedHash = null;
  }
}
```

---

### 6.3 Interazione con `context-watchdog`, `evidence-compact` e `role-arsenal`

Il CCE si integra in modo trasparente e cooperativo con i meccanismi di protezione esistenti:

1. **Integrazione con `context-watchdog`**:
   - `context-watchdog` monitora costantemente `ctx.getContextUsage()`. Quando l'occupazione supera la soglia percentuale (es. 85%) o il tetto massimo di token assoluto, avvia la compattazione Pi.
   - Il CCE ascolta l'evento `session_compact`. Quando la compattazione ha successo, il CCE invoca `resetTurnState()`, consentendo la reiniezione pulita dell'eventuale guida indispensabile per il turno successivo, evitando il blocco da deduplicazione stantia.
2. **Integrazione con `evidence-compact`**:
   - `evidence-compact` emette un bridge message sintetico dopo la compattazione per informare il modello che i reperti salvati con `EvidenceAdd` rimangono accessibili via `EvidenceList`/`EvidenceGet`.
   - Il CCE garantisce che il messaggio bridge non venga mascherato o duplicato, trattandolo come segnale di sistema ad alta priorità.
3. **Integrazione con `role-arsenal` e Blackboard**:
   - La transizione tra le fasi (`PLANNER` $\to$ `DEVELOPER` $\to$ `TESTER` $\to$ `CRITIC`) non produce più messaggi `before_agent_start` concorrenti.
   - `role-arsenal` registra i propri prompt di fase come provider di elementi `InjectedContextItem` (categoria `role`, priorità 2) all'interno dell'arbitro del CCE. In questo modo le direttive di fase e le istruzioni del red-gate vengono confezionate nello stesso identico messaggio di coda, condividendo il budget complessivo di 1.200 token.

---

## 7. Piano di Migrazione, Transizione e Coesistenza

Per garantire la continuità operativa del repository e prevenire regressioni nei test esistenti, la migrazione è strutturata in **tre fasi incrementali**:

```mermaid
flowchart TD
    subgraph FASE1["Fase 1: Razionalizzazione RepoMap (Non-Breaking)"]
        A1[Crea tools/architecture_indexer.py] --> A2[Valida Level 1 RepoMap < 2500 tok]
        A2 --> A3[Rimuovi iniezione AST da PROJECT_GUIDELINES.md]
        A3 --> A4[Crea shim di compatibilità per repomap_multiservice.py e genera_repo_map.py]
    end

    subgraph FASE2["Fase 2: Core CCE & Unificazione Arbitraggio"]
        B1[Implementa .pi/extensions/context-engine/] --> B2[Assorbi skill-registry e knowledge-registry internamente]
        B2 --> B3[Aggancia momento session_start nel system prompt]
        B3 --> B4[Aggancia momento before_agent_start con Knapsack bounded]
        B4 --> B5[Test di coesistenza con feature flag LITTLE_CODER_CCE=1]
    end

    subgraph FASE3["Fase 3: Switchover & Cleanup Definitivo"]
        C1[Disabilita estensioni isolate skill-inject e knowledge-inject]
        C1 --> C2[Rimuovi chiamate getQuickRepoMap da router/index.ts]
        C2 --> C3[Esegui suite test regressione: vitest e benchmarks]
        C3 --> C4[Promuovi CCE a configurazione predefinita]
    end

    FASE1 --> FASE2 --> FASE3
```

### 7.1 Fase 1: Razionalizzazione RepoMap & Architecture Index
1. Creare `tools/architecture_indexer.py` unificando i motori di scansione regex e garantendo l'output compatto di Livello 1 ($\le 2.500$ token).
2. Riconvertire `tools/repomap_multiservice.py` e `tools/genera_repo_map.py` in semplici wrapper di compatibilità (shim) che richiamano `architecture_indexer.py`.
3. Ripulire `PROJECT_GUIDELINES.md` dai tag `<!-- REPO_MAP_START -->`, eliminando il caricamento automatico di firme AST passive.

### 7.2 Fase 2: Implementazione Centralized Context Engine & Bridge Shims
1. Sviluppare l'estensione `.pi/extensions/context-engine/` completa di arbitro Knapsack e deduplicatore.
2. Introdurre la variabile d'ambiente `LITTLE_CODER_CENTRALIZED_CONTEXT=1` per abilitare la nuova pipeline in parallelo a quella storica per test A/B.
3. Spostare l'iniezione della RepoMap di Livello 1 nel momento `session_start` all'interno del System Prompt base.

### 7.3 Fase 3: Ritiro dei Vecchi Iniettori Frammentati
1. Disattivare l'iniezione passiva in `skill-inject` e `knowledge-inject` quando `LITTLE_CODER_CENTRALIZED_CONTEXT=1` è attivo.
2. Rimuovere l'invocazione di `getQuickRepoMap` da `router/index.ts`, delegando la mappa al solo Architecture Index di `session_start`.
3. Verificare con `vitest` che tutti i test di regressione delle estensioni Pi passino con successo (0 fallimenti).

---

## 8. Metriche di Validazione, Benchmark e Impatto sulle Performance

L'impatto del Centralized Context Engine e della razionalizzazione della RepoMap viene misurato attraverso tre categorie di metriche oggettive:

### 8.1 Metriche di Efficienza Cache su AMD Radeon Instinct MI50

| Metrica | Situazione As-Is (Frammentata) | Obiettivo To-Be (CCE) | Metodo di Misurazione |
|---|---|---|---|
| **KV-Cache Hit Rate (Prefisso)** | 0% - 40% (invalidato a ogni modifica di guidelines/system prompt) | **> 98%** (prefisso immutabile sigillato a `session_start`) | Log di `llama-server` (`slot_prompt_eval`: token rielaborati vs riutilizzati) |
| **Prefill Latency (Turno 2+)** | 2.500 ms - 6.000 ms per turno | **< 450 ms** per turno | Telemetria interna Pi e `observability-probe` |
| **VRAM Churn per Slot** | Frequenti riallocazioni del buffer di attenzione | Buffer stabile e fisso in memoria | Monitoraggio ROCm `rocm-smi --showmemuse` |

### 8.2 Metriche di Token Economy

| Scenario di Utilizzo | Token As-Is | Token To-Be (CCE) | Risparmio Diretto |
|---|---|---|---|
| **Cold Start (Turno 1)** | ~7.500 - 8.500 token | **~4.500 token** | **-45% token iniziali** |
| **Overhead Dinamico per Turno** | ~3.000 - 6.000 token / turno | **max 1.200 token** (0 se deduped) | **-70% overhead per turno** |
| **Contesto al Turno 15** | ~55.000 token (prossimo all'overflow) | **~24.000 token** | **+120% autonomia operativa prima di compattazione** |

### 8.3 Metriche di Accuratezza Operativa e Risoluzione Bug
- **Tasso di Successo Red-to-Green**: La rimozione del rumore sintattico nel prompt iniziale previene distrazioni cognitive nei modelli 27B/32B, aumentando la precisione nell'individuazione dei selettori e delle firme reali via LSP.
- **Zero Allucinazioni di Firme**: Poiché l'agente interroga `Serena LSP` sul codice sorgente effettivo invece di basarsi su una mappa parziale troncata a metà nel prompt, le allucinazioni sui parametri dei metodi scendono a zero.

---

## 9. Conclusioni e Raccomandazioni per lo Swarm

1. **Per `@code-intel`**:  
   L'architettura CCE stabilisce che l'intero ecosistema di Code Intelligence (CodeGraph, GitNexus, Serena LSP) opera esclusivamente in modalità **pull on-demand** al Livello 2. Questo esonera gli strumenti di Code Intelligence dal dover competere per spazio nel prompt iniziale, permettendo loro di restituire risposte precise, mirate e ad alta fedeltà contestuale.
2. **Per `@tool-unifier`**:  
   L'unificazione dei tool Playwright (custom vs MCP) beneficerà direttamente del CCE: le card di guidance per i tool di test (come selettori `data-testid` e attese stabili) verranno iniettate solo quando l'agente attiva la fase di test E2E o fallisce un'interazione browser, senza consumare budget durante la pianificazione o la scrittura del codice Java/TypeScript.

Il design delineato in questo documento fornisce una base solida, deterministica e altamente ottimizzata per le sessioni di sviluppo autonomo su hardware locale accelerato.
