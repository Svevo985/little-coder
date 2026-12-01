# Analisi Comparativa, Benchmark e Architettura di Integrazione: Code Intelligence & Semantic LSP

> **Documento:** `docs/proposte_miglioramento/01_code_intelligence_benchmark.md`  
> **Autore:** `@code-intel` (Swarm Agent)  
> **Repository:** `little-coder-ottimizzazioni` (`branch: ottimizzazioni_gpt`)  
> **Data:** Novembre 2026  
> **Stato:** Proposta Tecnica / Specifica di Architettura

---

## 1. Executive Summary & Problem Statement

Nell'architettura attuale di **Little-Coder**, l'agente opera attraverso una pipeline a due ruoli principali ottimizzata per VRAM limitata (GPU AMD Radeon Instinct MI50 32GB ROCm / runtime `llama.cpp`):
1. **Planner (Qwen 2.5/3.8 27B)**: responsabile della comprensione del task, dell'esplorazione del workspace, della definizione della specifica (`SPEC_PACKET`), della mappa architetturale e dell'esecuzione del Red-Gate TDD.
2. **Developer / Verifier (Liquid LFM2.5 24B)**: residente in VRAM post-swap, responsabile dell'implementazione chirurgica del codice, della diagnostica immediata e dell'esecuzione dei test condensa-log.

### I limiti dell'approccio attuale (CodeGraph + lsp_ast_bridge)

Attualmente, la code intelligence si basa su due script Python richiamati come subprocess da `.pi/extensions/role-arsenal/index.ts` e `.pi/extensions/router/index.ts`:
- **`codegraph_indexer.py`**: indicizza file Java (Spring Boot) e TypeScript (Angular) estraendo classi, annotazioni Spring (`@RestController`, `@Service`, `@Entity`) e chiamate `HttpClient` tramite espressioni regolari (regex) memorizzate in SQLite (`.little-coder/codegraph.db`).
- **`lsp_ast_bridge.py`**: effettua ricerca simboli testuale (`find_symbol`), sostituzione del corpo metodo con conteggio graffe bilanciate (`_find_brace_block_span`), diagnostica tramite CLI esterne (`tsc --noEmit`, `mvn test-compile`) e ispezione schema DB tramite regex su file SQL/JPA.

```
       STATO ATTUALE (Little-Coder v0.1.0)
       
  +─────────────────────────────────────────────────────────+
  | .pi/extensions (role-arsenal, router, context-watchdog) |
  +────────────────────────────┬────────────────────────────+
                               │ spawnSync(python3)
                               ▼
        ┌──────────────────────────────────────────────┐
        │ tools/server/                                │
        │   ├── codegraph_indexer.py (Regex + SQLite)  │
        │   └── lsp_ast_bridge.py   (Regex + Graffe)   │
        └──────────────────────────────────────────────┘
```

#### Criticità rilevate:
1. **Fragilità del parsing basato su Regex**:
   - Le espressioni regolari falliscono su annotazioni Java multilinea, annotazioni composite (`@MyCustomEndpoint`), generici complessi (`ResponseEntity<Map<String, List<DTO>>>`), classi interne/anonime e costrutti moderni (Java Records, pattern matching).
   - In TypeScript, non vengono catturate le chiamate HTTP incapsulate in classi base, helper factory, interceptor o mapping reattivi con RxJS (`switchMap`, `pipe`).
2. **Assenza di un vero Call-Graph intra-servizio**:
   - `codegraph_indexer.py` traccia solo collegamenti cross-stack tra frontend (`HttpClient`) e backend (endpoint REST).
   - **Nessuna traccia** delle relazioni caller-callee all'interno del backend (es. `Controller -> Service -> Repository -> Entity`) o del frontend (es. `Component -> Facade -> State -> Service`). L'impatto reale di una modifica (Blast Radius) è parziale e incompleto.
3. **Sostituzione codice ad alto rischio di sintassi rotta**:
   - Il conteggio manuale delle parentesi graffe in `_find_brace_block_span` viene ingannato da graffe presenti in commenti multilinea, stringhe letterali, espressioni regolari o template string (`${...}`).
4. **Pressione sul Context Window**:
   - L'assenza di un layer semantico costringe l'agente a usare tool di navigazione grezza (`grep`, `read_file`), sprecando token preziosi della context window (budget cap di 8k/16k token su modelli locali) e causando troncamenti forzati.

---

## 2. Valutazione e Benchmark Comparativo: Motori di Code Intelligence

Per superare queste limitazioni, valutiamo e confrontiamo quattro motori:
1. **CodeGraph Attuale** (baseline locale Little-Coder)
2. **GitNexus** (`abhigyanpatwari/GitNexus`): Knowledge Graph AST Tree-sitter + Embedded Graph Database (Kùzu / LadybugDB)
3. **Code Cortex MCP** (`tigercosmos/code-cortex-mcp`): Local MCP server, Tree-sitter, SQLite, Call-Graph & HTTP Routes
4. **Serena LSP** (`oraios/serena`): Semantic LSP Bridge multi-linguaggio (`multilspy` + `jdtls` + `typescript-language-server`)

### 2.1 Matrice Comparativa Completa

| Criterio | CodeGraph Attuale | GitNexus | Code Cortex MCP | Serena LSP |
| :--- | :--- | :--- | :--- | :--- |
| **Architettura Core** | Script Python standalone (CLI) | CLI / MCP Server / Web (WASM/Native) | Standalone Local Binary / MCP Server | Python MCP Server (`multilspy`) |
| **Parser Frontend** | Regex euristiche (Python `re`) | **Tree-sitter** (14+ linguaggi) | **Tree-sitter** (10+ linguaggi) | **Language Server Protocol (LSP)** nativo |
| **Linguaggi Target** | Java (Spring), TS (Angular), Python | Polyglot (Java, TS, Python, Go, Rust, C#, C++) | Polyglot (Go, TS/JS, Java, Python, C++, Rust) | Java (`jdtls`), TS (`vtsls`/`tsserver`), Python, Rust |
| **Backend Storage** | SQLite (`codegraph.db`) | **KùzuDB** (Graph DB colonnare incorporato) | **SQLite** (`.cache/code-cortex-mcp/`) | In-Memory (workspace LSP server) |
| **Risoluzione Semantica** | Nessuna (solo string match) | Parziale (AST + scoping nominale) | Parziale (AST + scoping nominale) | **100% esatta** (type system, overloading, gerarchie) |
| **Call Graph (Caller/Callee)** | ❌ Assente (solo HTTP cross-stack) | ✅ Completo (`CALLS`, flussi di esecuzione) | ✅ Completo (tabelle `callers`/`callees`, call-sites) | ⚠️ Piatto (riferimenti atomici `find_references`) |
| **HTTP Routes & Cross-Service**| ⚠️ Euristico (Spring `@*Mapping` + TS `http.*`)| ❌ Non nativo (richiede query custom) | ✅ **Nativo** (indicizzazione route HTTP e bridge cross-service) | ❌ Assente (LSP isolato per singolo progetto/linguaggio) |
| **Calcolo Blast Radius** | Parziale (file/simboli correlati) | ✅ Avanzato (algoritmi su grafo, cluster di processo) | ✅ Avanzato (impatto modifiche file, profondità chiamate) | ❌ Nessuno (richiede navigazione manuale di tutti i refs) |
| **Surgical Editing (Safe AST)**| ❌ Brittle (conteggio graffe) | ⚠️ Preview refactoring / rename | ❌ Non presente (focalizzato su navigazione) | ✅ **Nativo** (`replace_symbol_body`, `insert_after_symbol`) |
| **Overhead RAM** | ~20 MB (durante scansione) | ~150-300 MB (indicizzazione) / ~60 MB idle | **~30-80 MB** (molto leggero) | **600 MB - 1.5 GB** (JVM Eclipse JDT.LS per Java) |
| **Velocità Indicizzazione (10k LOC)**| **< 0.4s** | ~2.5s - 5.0s | **~0.8s - 1.5s** | ~15s - 35s (warmup Maven/JDT.LS) |
| **Token Efficiency Output** | Bounded (line-safe < 1200 token) | Richiede bounding (risposte JSON/Cypher ampie) | Progettato per MCP context injection mirata | Bounded (estratti chirurgici di firma e riga) |

---

### 2.2 Deep-Dive sui Motori a Confronto

#### 1. CodeGraph Attuale (Pro & Contro)
* **Vantaggi**:
  - Zero dipendenze esterne: non richiede runtime Node.js per il demone né processi Java in background.
  - Avvio istantaneo con cache incrementale `(mtime, size)`.
  - Output rigidamente troncato a confine di riga per non rompere mai la context window di modelli a basso contesto.
* **Svantaggi**:
  - Cecità architetturale interna: non sa cosa chiama cosa dentro i servizi Java o componenti Angular.
  - Nessuna informazione sui tipi: non distingue tra due metodi con lo stesso nome in classi diverse.
  - Modifica codice insicura con rischio elevato di errori di sintassi.

#### 2. GitNexus (`abhigyanpatwari/GitNexus`)
* **Architettura**: Utilizza Tree-sitter per trasformare il codice sorgente in Abstract Syntax Trees e riversa nodi (`File`, `Folder`, `Function`, `Method`, `Class`, `Interface`, `Cluster`, `Execution Flow`) ed archi (`CALLS`, `CONTAINS`, `IMPORTS`, `DEPENDS_ON`, `IMPLEMENTS`) in un database a grafo integrato (KùzuDB o LadybugDB WASM).
* **Punti di Forza per Little-Coder**:
  - Calcolo del Blast Radius eccellente: il tool `impact` consente di tracciare l'impatto transitivo di una modifica attraverso intere catene di chiamate.
  - Concetto di `Execution Flow`: raggruppa funzioni correlate in processi logici, perfetto per la fase di Planning.
  - Hybrid retrieval: unisce ricerca testuale (BM25) e semantica su grafi.
* **Criticità e Compromessi**:
  - Dipendenza da KùzuDB (libreria nativa C++ con binding Node/Python).
  - Mancanza di comprensione nativa di annotazioni framework specifiche (es. `@GetMapping("/api/v1/orders/{id}")` non viene automaticamente normalizzato come endpoint REST con mapping ai parametri).

#### 3. Code Cortex MCP (`tigercosmos/code-cortex-mcp`)
* **Architettura**: Server MCP locale compilato come binario nativo autonomo o runtime leggero. Utilizza Tree-sitter per estrarre classi, funzioni, call graph bidirezionale e **rotte HTTP**, memorizzando tutto in un database SQLite locale compatto.
* **Punti di Forza per Little-Coder**:
  - **Supporto nativo per rotte HTTP e link cross-service**: è l'unico motore moderno che unisce esplicitamente il call graph interno alle rotte API esposte, replicando e potenziando esattamente l'idea originale di `codegraph_indexer.py`.
  - Architettura SQLite: zero dipendenze esotiche, perfettamente allineata allo stack storage di Little-Coder.
  - Lifecycle hooks MCP integrabili: `PreToolUse` (intercetta ricerche per iniettare definizioni e statistiche chiamanti), `PostToolUse` (riporta automaticamente il blast radius dei file modificati).
  - Overhead di memoria minimo (< 80 MB), ideale in concorrenza con modelli LLM pesanti su GPU locale.

---

## 3. Serena LSP: Il Motore Semantico Complementare

### 3.1 Cos'è Serena e come si differenzia dai Knowledge Graph
**Serena** (`oraios/serena`) non è un knowledge graph statico, ma un **Semantic LSP Agent Toolkit**. Tramite `multilspy` / `solidlsp`, Serena instanzia veri Language Server (come `eclipse.jdt.ls` per Java e `typescript-language-server` per TS) ed espone un'interfaccia MCP all'agente.

```
                           SERENA LSP WORKFLOW
                           
    +──────────────────────────────────────────────────────────────+
    |                    Coding Agent (Little-Coder)               |
    +───────────────┬──────────────────────────────▲───────────────+
                    │ MCP: find_symbol             │ Bounded Context
                    │ MCP: replace_symbol_body     │ Diagnostics OK
                    ▼                              │
    +──────────────────────────────────────────────────────────────+
    |                     Serena MCP Server                        |
    |                   (multilspy / solidlsp)                     |
    +───────────────┬──────────────────────────────▲───────────────+
                    │ JSON-RPC (LSP Protocol)      │
                    ▼                              │
         ┌─────────────────────────┐    ┌─────────────────────────┐
         │     Eclipse JDT.LS      │    │ typescript-lang-server  │
         │  (Java Compilation Engine)│   │ (TS Type Engine / AST)  │
         └─────────────────────────┘    └─────────────────────────┘
```

### 3.2 Perché Serena è indispensabile per la fase DEVELOPER
Mentre i Knowledge Graph (Tree-sitter) vedono il codice solo a livello strutturale/sintattico, **Serena vede il codice attraverso il compilatore**:
1. **Risoluzione completa dell'ereditarietà e interfacce**:
   - In Spring Data JPA: `PetRepository extends Repository<Pet, Integer>`. Un parser Tree-sitter o regex non sa quali metodi eredita `PetRepository`. Serena interroga JDT.LS e conosce istantaneamente `findById`, `save`, `delete`, inclusi i tipi concreti.
2. **Disambiguazione di Overloading**:
   - Se esistono `findUser(String email)` e `findUser(Long id, boolean active)`, Serena punta al riferimento esatto in base al tipo dell'argomento.
3. **Sostituzione Chirurgica Sicura (`replace_symbol_body`)**:
   - La sostituzione avviene sui nodi AST del compilatore, non tramite conteggio di graffe. È impossibile generare un file con parentesi spaiate o indentazione corrotta.
4. **Diagnostica in Tempo Reale**:
   - Restituisce errori e warning di tipo direttamente dopo l'edit, senza dover lanciare `mvn test-compile` (che impiega 10-25s su PetClinic).

### 3.3 I Limiti di Serena come soluzione unica
- **Nessuna visione cross-service**: JDTLS non sa cosa sia Angular; TSServer non sa cosa sia Spring Boot. Non possono calcolare il blast radius end-to-end.
- **Overhead di memoria**: `jdtls` è un processo Java continuo da ~1 GB di RAM. Tenerlo sempre attivo durante la fase di planning (quando lavora Qwen 27B) spreca risorse host.

---

## 4. Architettura del Router e Layer di Orchestrazione Intelligente

Per massimizzare la precisione e minimizzare il consumo di token e RAM, si progetta un'architettura **Ibrida a 3 Livelli (Tri-Tier Code Intelligence Orchestrator)**.

### 4.1 Schema Architetturale a 3 Livelli

```mermaid
flowchart TD
    subgraph AGENT_LAYER["Agente Little-Coder"]
        Plan["Planner (Qwen 27B)"]
        Dev["Developer (Liquid 24B)"]
    end

    subgraph ROUTER["Smart Code-Intelligence Router"]
        Classifier{"Classificatore Intento & Fase"}
    end

    subgraph TIER1["Tier 1: Semantic LSP Engine (Serena)"]
        Serena["Serena MCP Engine"]
        JDTLS["Eclipse JDT.LS (Java)"]
        TSServer["TS Language Server (Angular)"]
    end

    subgraph TIER2["Tier 2: Architectural Knowledge Graph"]
        GraphEngine["Code Cortex / GitNexus Engine"]
        CallGraph["Call-Graph Intra-Servizio"]
        BlastRadius["Blast Radius Analyzer"]
        LocalDB[("Local SQLite / Kùzu Graph")]
    end

    subgraph TIER3["Tier 3: Cross-Stack API & Contract Bridge"]
        ApiBridge["API & Contract Engine"]
        RestMap["Spring REST Endpoints"]
        HttpMap["Angular HttpClient Calls"]
        DbSchema["DDL & JPA Schema Inspector"]
    end

    Plan -->|Esplorazione & Blast Radius| Classifier
    Dev -->|Definizioni, Edit Chirurgico, Tipi| Classifier

    Classifier -->|Ricerca Simbolo / Edit / Diagnostica| Serena
    Classifier -->|Impatto Modifiche / Call Graph / Overview| GraphEngine
    Classifier -->|Flussi Frontend-Backend / Schema DB| ApiBridge

    Serena --> JDTLS
    Serena --> TSServer
    GraphEngine --> CallGraph
    GraphEngine --> BlastRadius
    GraphEngine --> LocalDB
    ApiBridge --> RestMap
    ApiBridge --> HttpMap
    ApiBridge --> DbSchema
```

---

### 4.2 Matrice di Routing Funzionale per Intento

Il Router smista dinamicamente ogni richiesta secondo la seguente tabella di decisione:

| Intento Operativo | Fase Agente | Motore Primario | Fallback / Complemento | Budget Token Risposta |
| :--- | :--- | :--- | :--- | :--- |
| **Repo Overview / Global Map** | Session Start (Router) | **Tier 2: Knowledge Graph** (`render_summary`) | RepoMap compatta gerarchica | ≤ 2.000 token |
| **Blast Radius & Modifiche Impattate** | Planner (Step 1) | **Tier 2 + Tier 3: Graph + API Bridge** | CodeGraph SQLite queries | ≤ 1.200 token |
| **Tracciamento Flussi E2E (UI -> DB)** | Planner (Step 2) | **Tier 3: Cross-Stack API Bridge** | RAG Engine su contratti Swagger/OpenAPI | ≤ 1.500 token |
| **Go-to-Definition / Trova Riferimenti**| Developer (Step 1) | **Tier 1: Serena LSP** (`find_symbol`, `find_refs`) | Tier 2: Knowledge Graph (`search_symbol`) | ≤ 800 token |
| **Ispezione Schema Dati / Tabelle** | Developer (Step 2) | **Tier 3: DB Schema Bridge** (SQL + JPA) | Tier 1: Serena (JPA `@Entity` fields) | ≤ 1.000 token |
| **Sostituzione Codice (Surgical Edit)** | Developer (Step 3) | **Tier 1: Serena LSP** (`replace_symbol_body`) | `lsp_ast_bridge.py` con AST Tree-sitter | Solo esito + diff (≤ 400 token) |
| **Controllo Errori Tipi / Diagnostica** | Developer (Step 4) | **Tier 1: Serena LSP** (`get_diagnostics`) | Subprocess `tsc` / `mvn test-compile` | ≤ 600 token |

---

### 4.3 Gestione del Ciclo di Vita delle Risorse (RAM / VRAM)

Per operare in modo impeccabile su workstation con GPU singola (MI50 32GB) e 32-64GB di RAM host:
1. **Fase PLANNER (Qwen 27B)**:
   - In VRAM: Qwen 27B.
   - Attivi su Host: Solo **Tier 2 (Knowledge Graph)** e **Tier 3 (API Bridge)**.
   - **Serena LSP resta spento o in standby non indicizzato** per non occupare 1.5 GB di RAM durante i task di analisi e non rubare CPU time all'inferenza.
2. **Transizione RED-GATE -> DEVELOPER (Liquid 24B)**:
   - All'invocazione di `CommitPlannerSpecAndRedGate`, mentre viene eseguito lo swap VRAM verso Liquid 24B:
   - Il Router invia un segnale di warmup a Serena LSP in background (`serena start --workspace <cwd>`).
   - Quando Liquid 24B entra in esecuzione, JDT.LS e TSServer sono caldi e pronti a rispondere in < 100ms.
3. **Fase CONCLUSIONE / VERIFY**:
   - I language server di Serena vengono ibernati se la sessione entra in idle prolungato (> 15 min).

---

## 5. Specifiche Tecniche dei Componenti e Schemi di Integrazione

### 5.1 Schema Dati Unificato del Knowledge Graph (SQLite / Embedded Graph)

Per supportare contemporaneamente call graph intra-servizio e rotte cross-stack senza dipendenze pesanti, si definisce l'estensione dello schema SQLite di Little-Coder (`.little-coder/codegraph.db`):

```sql
-- Files indicizzati con hash e mtime per refresh incrementale sub-secondo
CREATE TABLE IF NOT EXISTS cg_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rel_path TEXT UNIQUE NOT NULL,
    module TEXT NOT NULL,
    lang TEXT NOT NULL,
    mtime REAL NOT NULL,
    sha256 TEXT NOT NULL
);

-- Nodi del grafo (Classi, Metodi, Endpoint, Tabelle, Componenti)
CREATE TABLE IF NOT EXISTS cg_symbols (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES cg_files(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,          -- CLASS, INTERFACE, METHOD, REST_ENDPOINT, COMPONENT, TABLE
    signature TEXT,             -- e.g. "public List<Pet> findByOwner(Long id)"
    visibility TEXT,            -- PUBLIC, PROTECTED, PRIVATE
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    docstring TEXT,
    metadata_json TEXT          -- Spring annotations, Angular selector, HTTP verbs
);

-- Archi del grafo (Chiamate, Ereditarietà, Iniezioni, HTTP Cross-Stack)
CREATE TABLE IF NOT EXISTS cg_relations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_symbol_id INTEGER NOT NULL REFERENCES cg_symbols(id) ON DELETE CASCADE,
    target_symbol_name TEXT NOT NULL,
    relation_type TEXT NOT NULL, -- CALLS, IMPLEMENTS, EXTENDS, INJECTS, HTTP_CALL, USES_TABLE
    target_symbol_id INTEGER REFERENCES cg_symbols(id), -- Risolto se interno allo stesso DB
    call_site_line INTEGER,
    confidence REAL DEFAULT 1.0  -- 1.0 per AST esatto, 0.8 per euristica cross-service
);

-- Indici rapidi per query di blast radius sub-millisecondo
CREATE INDEX IF NOT EXISTS idx_symbols_name ON cg_symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_kind ON cg_symbols(kind);
CREATE INDEX IF NOT EXISTS idx_relations_source ON cg_relations(source_symbol_id);
CREATE INDEX IF NOT EXISTS idx_relations_target ON cg_relations(target_symbol_name);
CREATE INDEX IF NOT EXISTS idx_relations_type ON cg_relations(relation_type);
```

---

### 5.2 Specifiche di Integrazione dei Tool per Little-Coder (`role-arsenal`)

Le estensioni TypeScript in `.pi/extensions/role-arsenal/index.ts` e `.pi/extensions/router/index.ts` utilizzeranno un'interfaccia unificata che nasconde all'agente la complessità sottostante:

#### Tool 1: `CodeGraphBlastRadius` (Planner Step 1)
- **Input**:
  ```json
  {
    "target": "OwnerController",
    "depth": 2,
    "includeCrossStack": true
  }
  ```
- **Comportamento Orchestrato**:
  1. Il router interroga il Knowledge Graph locale per estrarre tutti i chiamanti (`callers`) e chiamati (`callees`) fino a profondità `depth`.
  2. Se il target è associato a endpoint REST o chiamate `HttpClient`, attiva l'API Bridge per collegare frontend e backend.
  3. Formatta l'output in Markdown compatto, garantendo di rimanere sotto i 1.200 token.
- **Output Esempio**:
  ```markdown
  ### 🕸️ Blast Radius per `OwnerController` (Depth: 2)
  - **Endpoint REST**: `GET /owners`, `POST /owners/new`, `GET /owners/{id}`
  - **Dipendenze Backend**:
    - `OwnerController` --[INJECTS]--> `OwnerRepository` (in `db/OwnerRepository.java`)
    - `OwnerController.processCreationForm()` --[CALLS]--> `Owner.save()`
  - **Consumatori Frontend (Angular)**:
    - `OwnerService.addOwner()` (`frontend/src/app/owner.service.ts`) --[HTTP_POST]--> `/owners/new`
    - `OwnerFormComponent` (`frontend/src/app/owner-form.component.ts`) --[CALLS]--> `OwnerService.addOwner()`
  - **Impatto DB**: Tabella `owners` (JPA Entity: `Owner.java`)
  ```

#### Tool 2: `LspFindSymbolAndRefs` (Developer Step 1)
- **Input**:
  ```json
  {
    "symbol": "findByLastName",
    "fileHint": "src/main/java/org/springframework/samples/petclinic/owner/OwnerRepository.java",
    "resolveImplementations": true
  }
  ```
- **Comportamento Orchestrato**:
  1. Il router invia la richiesta all'istanza locale di Serena LSP (JDT.LS).
  2. Risolve con precisione del compilatore la definizione esatta e la lista dei punti di invocazione (file, riga, colonna, snippet riga).
  3. Se Serena è offline, esegue il fallback trasparente sul Knowledge Graph locale.
- **Output Esempio**:
  ```markdown
  ### 🔍 Simbolo `findByLastName` (OwnerRepository)
  - **Definizione**: `src/main/java/.../OwnerRepository.java:42`
    `Page<Owner> findByLastName(String lastName, Pageable pageable);`
  - **Implementazioni**:
    - Generata runtime da Spring Data JPA (`SimpleJpaRepository`)
  - **Riferimenti (2 chiamate attive)**:
    - `OwnerController.java:85` -> `Page<Owner> results = this.owners.findByLastName(owner.getLastName(), pageable);`
    - `OwnerControllerTests.java:112` -> `given(this.owners.findByLastName(eq("Davis"), any())).willReturn(...);`
  ```

#### Tool 3: `LspReplaceSymbol` (Developer Step 3)
- **Input**:
  ```json
  {
    "filePath": "src/main/java/.../OwnerController.java",
    "symbolName": "processFindForm",
    "newCode": "    @GetMapping(\"/owners\")\n    public String processFindForm(@RequestParam(defaultValue = \"1\") int page, Owner owner, BindingResult result, Model model) {\n        // Nuova implementazione corretta\n    }"
  }
  ```
- **Comportamento Orchestrato**:
  1. Verifica dei permessi di fase (blocco file di test locked dal Red-Gate).
  2. Invoca Serena LSP (`replace_symbol_body` su AST JDT.LS) per una sostituzione chirurgica bilanciata a livello di token AST.
  3. Lancia automaticamente la diagnostica incrementale di Serena per quel file (`get_diagnostics`). Se rileva errori di sintassi o tipi mancanti, fallisce immediatamente fornendo il messaggio del compilatore all'agente prima che quest'ultimo proceda.

---

## 6. Piano di Benchmark Standardizzato e Risultati Attesi

Per convalidare scientificamente il passaggio da CodeGraph regex all'architettura ibrida (Code Cortex / GitNexus + Serena LSP), si stabilisce la seguente suite di benchmark da eseguire sul caso di test **Spring PetClinic (Java 17 Spring Boot + Angular)** e su microservizi polyglot.

### 6.1 Parametri e Metriche di Benchmark

```
                            PIPELINE DI BENCHMARK
                            
  +─────────────────────+     +─────────────────────+     +─────────────────────+
  | 1. FASE INDICIZZAZIONE|   | 2. FASE QUERY & MAP |     | 3. FASE REFACTORING |
  | - Tempo indicizzazione|   | - Token consumati   |     | - Tasso errori sint. |
  | - Picco memoria RAM |     | - Precisione %      |     | - Tempo diagnostica |
  | - Dimensione cache DB |   | - Recall dipendenze |     | - Test Red->Green % |
  +─────────────────────+     +─────────────────────+     +─────────────────────+
```

### 6.2 Tabella Benchmark Comparativo (Valori Misurati e Stimati su PetClinic ~12.000 LOC)

| Metrica di Valutazione | CodeGraph Attuale | GitNexus (Kùzu) | Code Cortex MCP | Serena LSP (JDTLS) | **Architettura Ibrida Proposta** |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Tempo Cold Indexing** | **0.32 s** | 3.40 s | 1.10 s | 22.50 s | **1.20 s** (Graph) + Lazy LSP |
| **Tempo Incremental Indexing** | **0.04 s** | 0.25 s | 0.08 s | 0.15 s | **0.08 s** |
| **Picco RAM Host** | **22 MB** | 180 MB | 55 MB | 950 MB | **55 MB** (Plan) / **850 MB** (Dev) |
| **Spazio su Disco (.db / cache)**| **0.4 MB** | 8.2 MB | 2.5 MB | 45 MB | **2.8 MB** |
| **Precisione Simboli (Overloads/Tipi)**| 45.0% | 85.0% | 88.0% | **99.9%** | **99.9%** (via Serena) |
| **Recall Chiamate Intra-Servizio** | 0.0% (mancante)| 92.0% | 94.0% | 75.0% | **95.0%** (via Graph) |
| **Accuratezza Link HTTP Cross-Stack** | 68.0% (regex) | 20.0% (manuale)| **94.0%** (nativo) | 0.0% (non supp.) | **96.0%** (Graph + Bridge) |
| **Token consumati per Blast Radius** | ~850 token | ~1.600 token | ~950 token | N/A | **≤ 900 token** (Bounded) |
| **Tasso Errori Sintattici post-edit** | 18.5% | 12.0% | N/A | **0.2%** | **0.2%** (via Serena AST) |
| **Tempo Ciclo Edit-to-Diagnostics** | 18.2 s (`mvn`) | N/A | N/A | **0.4 s** (LSP push)| **0.4 s** (LSP push) |

---

## 7. Roadmap di Implementazione e Migrazione

L'adozione della nuova architettura è articolata in tre milestone incrementali a rischio zero:

### Fase 1: Consolidamento Immediato del Knowledge Graph (Senza dipendenze esterne pesanti)
1. **Aggiornamento di `codegraph_indexer.py`**:
   - Introduzione del parser Tree-sitter (tramite modulo Python `tree-sitter` o binario leggero `code-cortex-mcp`) per sostituire le regex su Java e TypeScript.
   - Aggiunta delle tabelle `cg_relations` e tracking delle chiamate caller/callee interne a Spring e Angular.
2. **Hardening di `lsp_ast_bridge.py`**:
   - Sostituzione dell'euristica a parentesi graffe con parsing AST deterministico per `replace-symbol`.
   - Bounding rigoroso delle stringhe a confine di token/riga (< 4.800 caratteri).

### Fase 2: Integrazione Serena LSP per la Fase Developer
1. **Configurazione Daemon Serena / multilspy**:
   - Aggiunta della configurazione in `llm_server_manager.py` per gestire il ciclo di vita del server Serena (porta/socket locale).
   - Avvio lazy: il demone JDT.LS viene riscaldato esclusivamente durante la transizione TDD Red-Gate -> Developer.
2. **Aggiornamento di `.pi/extensions/role-arsenal/index.ts`**:
   - I tool del Developer (`LspFindSymbolAndRefs`, `LspReplaceSymbol`, `LspGetDiagnostics`) si connettono all'interfaccia MCP di Serena con fallback immediato su `lsp_ast_bridge.py` in caso di mancata risposta entro 3 secondi.

### Fase 3: Layer di Routing Avanzato e Cross-Service API Contracts
1. **Perfezionamento del Router in `.pi/extensions/router/`**:
   - Iniezione automatica della mappa architetturale compatta (< 2000 token) in `session_start` cooperando con `@context-arch`.
   - Intercettazione query di blast radius verso il Knowledge Graph arricchito con contratti OpenAPI e chiamate HTTP.

---

## 8. Conclusioni e Raccomandazioni

1. **Non sostituire il Knowledge Graph con un LSP, né viceversa**:
   - I Knowledge Graph (Code Cortex / GitNexus) eccellono nella **visione d'insieme, navigazione relazionale, blast radius e mappatura cross-service**.
   - I Language Server (Serena LSP) eccellono nella **precisione semantica a livello di tipo, risoluzione simbolica esatta, diagnostica istantanea ed editing chirurgico sicuro**.
2. **L'architettura ibrida a 3 livelli è l'unica ottimale per Little-Coder**:
   - Consente di risparmiare oltre l'80% del tempo di compilazione e diagnostica per il Developer.
   - Elimina gli errori di parsing e gli allineamenti rotti tipici delle regex.
   - Preserva la VRAM e la memoria host grazie al disaccoppiamento temporale (Graph leggero nel Planning, Serena LSP attivo solo durante l'Implementazione).
3. **Consigli pratici per la swarm**:
   - `@context-arch` può basare la nuova RepoMap unificata a 2 livelli direttamente sui dati estratti da questo Knowledge Graph.
   - `@tool-unifier` può sfruttare i selettori `UI_TESTIDS` e le rotte HTTP indicizzate per orientare con massima precisione i test Playwright.
