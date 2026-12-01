# Proposta di Miglioramento 03: Unificazione Tool Playwright, Testbed Rapido a 3 Bug e Audit di Sicurezza

**Autore:** `@tool-unifier`  
**Repository:** `/home/user/local-ai/src/little-coder-ottimizzazioni`  
**Branch:** `ottimizzazioni_gpt`  
**Data:** 23 Novembre 2026  
**Stato:** Proposta Architetturale / Piano di Implementazione  

---

## Executive Summary

Questo documento affronta tre aree critiche per l'efficacia, la velocità di sperimentazione e l'affidabilità in produzione dell'infrastruttura di **Little Coder**:

1. **Unificazione del Browser Engine e Razionalizzazione dei Tool Playwright**:
   Risoluzione della duplicazione tra i tool custom (`.pi/extensions/browser/`) e il server `@playwright/mcp` (`/root/.local/share/llama-playwright-mcp/`). Attualmente la presenza di due stack paralleli causa spreco di token (fino a 4.000 token spesi solo in dichiarazioni di schema ridondanti), conflitti di runtime (Node v18 vs v24), raddoppio della memoria occupata dai processi Chromium (800MB–1.5GB) e disallineamento rispetto alle esigenze del **Critic** (Anti-Blind WebGL approval, zero console errors, conservazione del contesto tramite retention pruning). Definiamo un'unica interfaccia primaria standardizzata, snella e conforme ai guardrail del Critic.

2. **Testbed Rapido a 3 Bug (Alternativa Agile al Benchmark PetClinic)**:
   Il benchmark attuale basato su Spring PetClinic con 22 bug distribuiti presenta colli di bottiglia severi per i cicli di ottimizzazione continui: tempi di build JVM/Maven di 30–60 secondi a ciclo, suite completa da 45–90 minuti, e uno spazio di ricerca enorme (24.000 token di codice iniettato). Viene progettato **"Fast3-Bench"**, un testbed ultra-rapido (esecuzione test < 1.5 secondi, ciclo completo < 3 minuti) incentrato su 3 bug complessi, ortogonali e tipici di architetture industriali (Race Condition TOCTOU su prenotazione asincrona, Deserializzazione DTO e perdita di precisione monetaria IEEE-754, Cascade Retry Storm e Resource Leak con starvation di connessioni HTTP).

3. **Audit di Sicurezza e Guardrail Architetturali**:
   Valutazione approfondita del demone **Server Manager (porta 8082)** e dell'isolamento dei subagent/MCP. L'audit evidenzia che l'attuale demone è privo di autenticazione, configurato con CORS wildard (`*`), in ascolto su `0.0.0.0` e vulnerabile ad attacchi CSRF/Drive-by e DoS tramite manipolazione di parametri (`ctx`, percorsi modello). Inoltre, la delega a Tailscale come unico perimetro di sicurezza non copre i rischi originati da processi locali compromessi o altri host della rete mesh. Vengono definiti permessi MCP distinti (Read/Write/Exec), isolamento e sanitizzazione delle credenziali nei subagent e una roadmap di hardening per la porta 8082.

---

## Capitolo 1: Unificazione Playwright & Browser Tools

### 1.1 Analisi dello Stato dell'Arte e Sovrapposizioni

Nel repository coesistono due distinte implementazioni di automazione browser:

| Caratteristica | Tool Custom (`.pi/extensions/browser/`) | Playwright MCP (`/root/.../llama-playwright-mcp/`) |
| :--- | :--- | :--- |
| **Integrazione** | Estensione nativa nel runtime dell'agente Pi (`@earendil-works/pi-coding-agent`) | Server esterno MCP invocato via STDIO da `llama-server` (`--mcp-servers-config`) |
| **Linguaggio / Runtime** | TypeScript / Node.js in-process (`import('playwright')`) | Node.js standalone CLI (`@playwright/mcp` v0.0.83) via bash wrapper |
| **Versione Node.js Richiesta** | Node.js v18+ compatibile | **Richiede Node.js >= 20** (fallisce con crash su Node v18 di sistema se `PATH` non è manipolato) |
| **Numero di Tool Esposti** | **10 tool mirati**: `BrowserNavigate`, `BrowserClick`, `BrowserType`, `BrowserSelect`, `BrowserScroll`, `BrowserExtract`, `BrowserBack`, `BrowserHistory`, `BrowserScreenshot`, `BrowserErrors` | **20+ tool estesi**: `browser_navigate`, `browser_click`, `browser_type`, `browser_snapshot`, `browser_take_screenshot`, `browser_console_messages`, `browser_drag`, `browser_drop`, `browser_hover`, `browser_press_key`, `browser_evaluate`, ecc. |
| **Consumo Token di Schema** | ~1.100 token | ~3.800–4.500 token |
| **Tracciamento Errori (Console / Net)** | Automatico: intercetta `console.error`, `pageerror`, HTTP status >= 400 (salvati in `sess.consoleErrors` e `networkErrors`) | Tramite tool separati (`browser_console_messages`), nessun log automatico delle risposte HTTP 4xx/5xx |
| **Gestione Contesto e Token** | Integrato con `.pi/extensions/browser-extract-retention` (mantiene solo le ultime 2 estrazioni grezze, pota le vecchie con riferimenti a Evidence) | Restituisce alberi completi di accessibilità (`browser_snapshot`) che generano tra 5.000 e 25.000 token per singola chiamata |
| **Supporto Critic / Anti-Blind** | Pienamente allineato con le invarianti di collaudo WebGL, screenshot su file system e report errori immediato | Generico; orientato all'esplorazione web standard, privo dei vincoli specifici di validazione Anti-Blind |

### 1.2 Criticità Architetturali Riscontrate

1. **Conflitto di Runtime Node.js**:
   - Lo script wrapper `/root/.local/share/llama-playwright-mcp/run-playwright-mcp.sh` forza `PATH="/usr/bin:$PATH"`.
   - Nel sistema host, `/usr/bin/node` è **Node.js v18.19.1**.
   - `@playwright/mcp` termina immediatamente con errore irreversibile:
     ```
     You are running Node.js 18.19.1.
     Playwright requires Node.js 20 or higher.
     Please update your version of Node.js.
     ```
   - Node v24 è installato in `/home/user/.nvm/versions/node/v24.17.0/bin/node`, ma il wrapper non ne tiene conto.

2. **Saturazione del Context Window e Collisione di Schemi**:
   - Se entrambi gli stack vengono registrati nel prompt o nelle chiamate di tool (ad es. llama-server che inietta gli MCP tool a livello di modello, e Pi Agent che inietta le sue extension), il modello si trova di fronte a definizioni duplicate con convenzioni diverse (`BrowserClick` vs `browser_click`, `BrowserNavigate` vs `browser_navigate`).
   - Questa ridondanza spreca oltre 4.500 token di solo system prompt e induce allucinazioni sulla selezione del tool corretto.

3. **Duplicazione dell'Impronta di Memoria (RAM / VRAM)**:
   - Ciascuno stack avvia una propria istanza di Chromium con relativo user-data-dir. Due browser aperti in contemporanea consumano tra 800MB e 1.5GB di RAM e rischiano conflitti su porte di debug CDP o directory di cache lock.

4. **Perdita dei Guardrail del Critic in MCP Standalone**:
   - La metodologia Little Coder prescrive un controllo severo del frontend WebGL/Canvas (`skills/LITTLE_CODER_MASTER_SKILLS.md`): divieto di auto-certificazione da stringhe DOM e requisito categorico di 0 errori in console.
   - I tool MCP standard non collegano in modo trasparente l'errore di rete HTTP 404/500 al fallimento di navigazione e non espongono un report sintetico accoppiato allo screenshot.

---

### 1.3 Specifica della Nuova Interfaccia Primaria Unificata: `UnifiedBrowser`

Per eliminare ogni duplicazione e massimizzare l'efficienza dei token preservando l'integrità del workflow **Planner -> Developer -> Critic**, viene adottata come **unica interfaccia primaria** l'estensione nativa Little Coder (rinominata con namespace standard snake_case o PascalCase coerente). 

Se l'architettura necessita di servire anche modelli remoti o contesti agnostici via protocollo MCP, l'interfaccia nativa viene compilata come server MCP unico, esponendo esattamente questo set compatto di **9 tool essenziali**:

```mermaid
flowchart TD
    subgraph LLMAgent["Agent / Critic Context"]
        A["LLM Inference Loop"]
    end

    subgraph UnifiedBrowserAPI["Unified Browser Interface"]
        direction TB
        T1["browser_navigate (URL, wait, timeout)"]
        T2["browser_click (selector, role, name)"]
        T3["browser_type (selector, text, enter)"]
        T4["browser_select (selector, value)"]
        T5["browser_scroll (direction, amount)"]
        T6["browser_extract (offset, selector, mode)"]
        T7["browser_screenshot (path, fullPage)"]
        T8["browser_errors (limit)"]
        T9["browser_evaluate (script)"]
    end

    subgraph CoreEngine["Playwright Core (Node v24 Engine)"]
        P1["Chromium Headless / Headful Instance"]
        P2["Network Interceptor (HTTP >= 400)"]
        P3["Console & PageError Interceptor"]
        P4["Disk Storage (/screenshots)"]
    end

    subgraph RetentionLayer["Context Protection (.pi/extensions/browser-extract-retention)"]
        R1["Prune Raw Extract > 2 Turns"]
        R2["Evidence Store Cross-Link"]
    end

    A --> UnifiedBrowserAPI
    UnifiedBrowserAPI --> CoreEngine
    T6 -.-> RetentionLayer
    T7 --> P4
    P2 & P3 --> T8
    P2 & P3 -.-> T7
```

#### Definizione del Set Unificato di Tool

1. **`browser_navigate`**
   - **Scopo:** Navigazione deterministica con attesa dello stato del documento.
   - **Parametri:**
     - `url` (string, required): URL target (http/https).
     - `waitUntil` (string, optional: `"domcontentloaded"` | `"load"` | `"networkidle"`, default: `"domcontentloaded"`).
     - `timeout` (number, optional, default: 20000 ms).
   - **Risposta Compatta:** `Status: 200 | Title: 'Dashboard' | URL: https://... [Errors: 0]`. Se vengono rilevati errori di rete 4xx/5xx o eccezioni JS durante il caricamento, la risposta include un alert immediato `⚠️ Attention: 2 errors captured`.

2. **`browser_click`**
   - **Scopo:** Interazione con elementi cliccabili tramite semantica robusta.
   - **Parametri:**
     - `selector` (string, optional): Selettore CSS o XPath.
     - `role` (string, optional): Ruolo ARIA (`button`, `link`, `checkbox`, ecc.).
     - `name` (string, optional): Nome accessibile associato al ruolo (getByRole).
     - `timeout` (number, optional, default: 8000 ms).
   - **Vantaggio Token:** Consente l'uso diretto di semantica ad alto livello (`role='button', name='Salva'`) senza dover iniettare alberi di 20.000 token per estrarre id interni.

3. **`browser_type`**
   - **Scopo:** Compilazione campi form, input di ricerca, filtri.
   - **Parametri:**
     - `selector` (string, required): Selettore del target.
     - `text` (string, required): Testo da digitare.
     - `clear` (boolean, optional, default: true): Svuota il campo prima della digitazione.
     - `enter` (boolean, optional, default: false): Invia il tasto Invio post-digitazione.

4. **`browser_select`**
   - **Scopo:** Selezione opzioni da dropdown `<select>`.
   - **Parametri:**
     - `selector` (string, required): Selettore del tag select.
     - `value` (string, required): Valore o etichetta dell'opzione.

5. **`browser_scroll`**
   - **Scopo:** Scorrimento della viewport per caricamento dinamico (infinite scroll) o navigazione.
   - **Parametri:**
     - `direction` (string: `"up"` | `"down"` | `"top"` | `"bottom"`).
     - `amount` (number, optional, default: 600 px).

6. **`browser_extract`**
   - **Scopo:** Estrazione testuale intelligente del contenuto della pagina senza saturare la memoria di lavoro.
   - **Parametri:**
     - `selector` (string, optional, default: `"body"`).
     - `mode` (string: `"readable"` | `"full"`, default: `"readable"`).
     - `offset` (number, optional, default: 0): Indice del blocco (chunk da 2048 caratteri).
   - **Ottimizzazione Token:**
     - In modalità `readable`, rimuove selettivamente `script`, `style`, `noscript`, `iframe`, `nav`, `header`, `footer`, `aside`, `form`.
     - Risposta formattata con indicatore di paginazione: `[Page 1/4 | Chars 0-2048 of 7812 | URL: ...]`.

7. **`browser_screenshot`**
   - **Scopo:** Strumento fondamentale per l'approvazione visiva del Critic (giochi 3D, canvas, dashboard, layout responsive).
   - **Parametri:**
     - `path` (string, optional, default: `"screenshots/screen-<timestamp>.png"`).
     - `fullPage` (boolean, optional, default: false).
   - **Output per l'Agente:** Salva l'immagine **esclusivamente su disco**. Restituisce al modello solo il percorso file assoluto, la risoluzione, il titolo della pagina e l'elenco immediato di eventuali errori JS attivi. **Nessun payload Base64 viene inviato al contesto**, risparmiando dai 5.000 ai 15.000 token per scatto.

8. **`browser_errors`**
   - **Scopo:** Verifica di conformità del Critic per il criterio "Zero Errori".
   - **Parametri:**
     - `limit` (number, optional, default: 15).
   - **Output:** Lista cronologica distinta di `[CONSOLE_ERROR]` e risposte fallite `[HTTP_4xx/5xx]` con metodo, URL e snippet di body.

9. **`browser_evaluate`**
   - **Scopo:** Ispezione mirata ad alto controllo (es. leggere variabili globali WebGL come `window.__sceneLoaded`, o verificare lo stato di un motore audio).
   - **Parametri:**
     - `script` (string, required): Espressione JavaScript da valutare nel contesto della pagina.
   - **Restrizioni:** Solo per espressioni che ritornano dati serializzabili (max 1 KB di risposta).

---

### 1.4 Preservazione dei Requisiti Critic & Anti-Blind Approval

Il ruolo del Critic non deve essere compromesso. Le invarianti stabilite in `skills/LITTLE_CODER_MASTER_SKILLS.md` vengono garantite e rafforzate:

1. **Divieto di Auto-Certificazione su Stringhe DOM**:
   L'agente non può approvare una funzionalità (es. rendering WebGL Three.js o flusso di carrello) semplicemente leggendo un elemento di testo inserito artificiosamente dal Coder (es. `<div id="status">OK</div>`). Il Critic deve eseguire `browser_screenshot` e analizzare lo stato effettivo.

2. **Requisito Tassativo di Zero Errori di Console**:
   Ogni operazione di navigazione e screenshot verifica lo stato di `sess.consoleErrors` e `sess.networkErrors`. Se sono presenti eccezioni JS, crash da shader WebGL o fallimenti API (HTTP 500/404), la risposta del tool lo evidenzia con un banner `⚠️ CRITICAL: Page has unhandled errors`. Il Critic ha il vincolo di emettere categoricamente `VERDICT: DA CORREGGERE`.

3. **Integrazione con Context Retention (`browser-extract-retention`)**:
   L'estensione `browser-extract-retention` monitora l'evento `context` di Pi Agent:
   - Solo i **2 risultati di estrazione più recenti** restano in forma grezza nel contesto (il tempo necessario al modello per analizzarli).
   - I risultati più vecchi vengono automaticamente compattati in un placeholder sintetico contenente l'URL di provenienza e gli ID di evidenza salvati tramite `EvidenceAdd`.
   - Questa sinergia consente all'agente di navigare decine di pagine documentali senza superare la soglia di degradazione dell'attenzione del modello LLM.

---

## Capitolo 2: Testbed Rapido a 3 Bug (Alternativa Agile a PetClinic)

### 2.1 Limiti e Colli di Bottiglia del Benchmark PetClinic a 22 Bug

La suite Spring PetClinic con 22 difetti derivati dalla tassonomia Fudan TrainTicket (`TRAINTICKET_FAULT_CATALOG`) rappresenta un banco di prova eccellente per la validazione finale di lungo corso. Tuttavia, come strumento di sviluppo iterativo per ottimizzare prompt, strategie di inferenza o componenti di code intelligence, presenta colli di bottiglia proibitivi:

1. **Overhead di Compilazione JVM e Avvio Spring Boot**:
   - Ogni esecuzione di collaudo (`mvn clean test` o `./mvnw test`) richiede dai 25 ai 60 secondi solo per scaricare/verificare plugin, compilare il bytecode e avviare il container Spring con il database H2 in-memory.
   - Se l'agente effettua 15 tentativi di modifica durante una sessione, solo i tempi morti di compilazione superano i 15 minuti.

2. **Eccessiva Estensione dello Spazio di Ricerca**:
   - 22 bug distribuiti su oltre 24.000 token di codice iniettato disperdono l'attenzione del modello su 4 workflow complessi contemporaneamente (concorrenza, code asincrone, contratti di fatturazione, pooling database).
   - Un singolo benchmark completo dura tra 45 e 90 minuti su hardware locale (Liquid 24B o Qwen 27B), rendendo impossibile una profilazione agile A/B delle singole ottimizzazioni architetturali.

### 2.2 Progettazione di "Fast3-Bench": Specifiche del Testbed Agile

Per consentire una validazione rapida (< 3 minuti per intero ciclo agente, test suite completata in < 1.5 secondi), viene progettato il testbed **Fast3-Bench**.

- **Stack Tecnologico:** Python 3.11+ con `FastAPI`, `asyncio`, `Pydantic v2` e test runner `pytest` (oppure TypeScript con `Fastify` + `vitest`).
- **Dimensione del Codebase:** ~900 righe di codice totali, suddivise in 5 moduli chiari.
- **Tempo di Esecuzione Suite Test:** **< 1.2 secondi**.
- **Complessità Reale:** I tre difetti selezionati non sono semplici errori di sintassi o typo, ma riproducono esattamente le 3 classi di problemi distributi e asincroni più insidiosi del catalogo originale (Concorrenza/Stato, Contratti/Calcolo Numerico, Resilienza/Risorse).

```mermaid
graph LR
    subgraph Fast3Architecture["Fast3 Micro-Platform Architecture"]
        API["API Gateway / Controller (app.py)"]
        BookingMod["Booking & Inventory Engine (booking.py)"]
        BillingMod["Billing & Ledger Bridge (billing.py)"]
        NotifierMod["Notification & Dispatch Client (notifier.py)"]
        Storage["Atomic In-Memory Store (store.py)"]
    end

    API --> BookingMod
    API --> BillingMod
    BookingMod --> Storage
    BillingMod --> NotifierMod
    NotifierMod --> RemoteGateway["Downstream Mock Gateway"]

    subgraph The3Bugs["The 3 Industrial Faults"]
        B1["Bug 1: TOCTOU Concurrency Race (Slot Double-Booking)"]
        B2["Bug 2: DTO Key Drop & Financial Precision Loss (Decimal/JSON)"]
        B3["Bug 3: Unbounded Retry Cascade & Session Resource Leak"]
    end

    B1 -.-> BookingMod
    B2 -.-> BillingMod
    B3 -.-> NotifierMod
```

---

### 2.3 I 3 Bug Industriali di Fast3-Bench

#### Bug 1: Concurrency Race Condition & Lost Update (TOCTOU su Slot Asincroni)
- **Modulo:** `services/booking_service.py`
- **Sintomo nel Test:** Sotto carico concorrente simulato con `asyncio.gather` (10 richieste contemporanee per l'ultimo posto disponibile), il contatore dei posti scende sotto zero e vengono emesse 2 o più conferme per lo stesso slot.
- **Causa Radice:** Pattern non atomico *Check-Then-Act* (TOCTOU):
  ```python
  # CODICE BUGGATO
  async def reserve_slot(self, slot_id: str, user_id: str) -> bool:
      slot = await self.store.get_slot(slot_id)
      if slot["available_capacity"] > 0:
          # Finestra di gara: switch del loop asincrono prima dell'aggiornamento
          await asyncio.sleep(0.01) 
          slot["available_capacity"] -= 1
          slot["reservations"].append(user_id)
          await self.store.save_slot(slot_id, slot)
          return True
      return False
  ```
- **Risoluzione Attesa:** Introduzione di una primitiva di lock asincrono per risorsa (`asyncio.Lock` granulare per chiave) oppure logica di *Optimistic Locking* basata su campo `version` / operazione atomica di confronto e scambio (CAS).
- **Competenza Verificata:** Comprensione di race condition asincrone, consistenza dei dati e sincronizzazione concorrente senza introdurre deadlock.

#### Bug 2: Distributed Contract Key Dropping & IEEE-754 Monetary Precision Loss
- **Modulo:** `services/billing_bridge.py`
- **Sintomo nel Test:** 
  1. I test di quadratura contabile falliscono per discrepanze di millesimi di centesimo (es. calcolo totale fattura con aliquote multiple e sconti percentuali).
  2. Le notifiche di addebito trasmesse al webhook del cliente arrivano prive dei campi `transaction_trace_id` e `client_vat_number`.
- **Causa Radice:**
  1. Utilizzo di tipi `float` nativi standard IEEE-754 per somme monetarie anziché aritmetica a precisione fissa `Decimal` con arrotondamento esplicito `ROUND_HALF_UP`:
     ```python
     # CODICE BUGGATO
     subtotal = sum(item["quantity"] * float(item["unit_price"]) for item in items)
     tax = subtotal * 0.22
     total = round(subtotal + tax, 2) # Perde centesimi su aggregazioni complesse
     ```
  2. Serializzazione e mappatura DTO che scarta chiavi camelCase/snake_case a causa di `alias_generator` non configurato o dizionario intermedio che estrae solo un sottoinsieme rigido di attributi.
- **Risoluzione Attesa:** Adozione di `Decimal` per tutti i calcoli monetari e aggiornamento dello schema Pydantic/DTO con corretto aliasing bidirezionale e conservazione integrale dei metadati del contratto.
- **Competenza Verificata:** Integrità dei contratti inter-servizio, serializzazione rigorosa e precisione contabile.

#### Bug 3: Fault Propagation Storm & Connection Pool Resource Leak
- **Modulo:** `clients/downstream_notifier.py`
- **Sintomo nel Test:** Quando il mock del server di notifica restituisce codici HTTP 422 (Unprocessable Entity) o 503 temporanei, il test va in timeout (stallo), il pool di connessioni HTTP si satura sollevando `ClientPayloadError / TooManyOpenFiles`, e l'eccezione non intercettata abbatte il worker.
- **Causa Radice:**
  1. Funzione di retry ricorsiva senza backoff esponenziale, senza jitter e senza controllo del codice di stato (ritenta anche su errori 4xx non ripristinabili).
  2. Mancata chiusura della sessione client HTTP (`aiohttp.ClientSession` creata per ogni tentativo senza context manager `async with` o `try-finally`), causando il leak dei descrittori di socket.
- **Risoluzione Attesa:** Bounded retry policy (max 3 tentativi) limitata agli errori 5xx/timeout, backoff esponenziale con decoratore o loop iterativo, gestione corretta del ciclo di vita della sessione HTTP e rilascio immediato delle risorse.
- **Competenza Verificata:** Resilienza dei sistemi distribuiti, prevenzione dei cascade failure storm e corretta gestione del ciclo di vita dei socket di rete.

---

### 2.4 Matrice di Confronto: PetClinic-22 vs Fast3-Bench

| Parametro | Spring PetClinic (22 Bug) | Fast3-Bench (3 Bug) | Vantaggio Ottimizzazione |
| :--- | :--- | :--- | :--- |
| **Tempo Singola Esecuzione Test** | 30 – 60 secondi | **0.8 – 1.2 secondi** | **~40x più veloce** |
| **Tempo Ciclo Completo Agente** | 45 – 90 minuti | **2 – 4 minuti** | **~25x più rapido per iterazione** |
| **Overhead Ambiente** | JVM, Maven Wrapper, ~800MB RAM | Python runtime / Pytest (< 50MB RAM) | Minimo impatto sulle risorse VRAM/RAM della workstation |
| **Complessità Concettuale** | Molto Alta (22 bug distribuiti) | Concentrata (3 archetipi industriali chiave) | Isolamento immediato della causa di fallimento |
| **Ripristino Baseline (Reset)** | Script pesante (estrazione zip, git checkout lenti) | Script atomico (`reset_testbed.py`) in 40ms | Feedback immediato tra tentativi consecutivi |

---

## Capitolo 3: Audit di Sicurezza e Guardrail Architetturali

### 3.1 Analisi delle Vulnerabilità del Server Manager (Porta 8082)

L'analisi del sorgente `tools/server/llm_server_manager.py` evidenzia diverse criticità di sicurezza rilevanti:

```python
# tools/server/llm_server_manager.py:630
def run_manager_server(host="0.0.0.0", port=8082):
    server = ThreadingHTTPServer((host, port), ManagerHTTPHandler)
```

1. **Binding Incondizionato su `0.0.0.0`**:
   - Il server apre la porta TCP 8082 su tutte le interfacce di rete attive (Ethernet locale, Wi-Fi, interfaccia Tailscale, loopback). Se l'host si trova su una rete locale condivisa o con IP pubblico, il pannello di controllo della GPU è esposto a chiunque.

2. **Assenza Totale di Autenticazione e Autorizzazione**:
   - Gli endpoint critici `/api/start-model` e `/api/stop-model` accettano richieste POST arbitrarie senza richiedere token di autenticazione, password, API key o verifica della sessione.
   - Qualsiasi dispositivo in rete in grado di raggiungere l'indirizzo IP può terminare istantaneamente il modello LLM in esecuzione, rimpiazzarlo con un altro modello o lanciare ripetutamente processi `llama-server`.

3. **CORS Permissivo (`Access-Control-Allow-Origin: *`)**:
   - Il gestore `do_OPTIONS` e i metodi correlati abilitano esplicitamente `*` per ogni origine.
   - **Scenario di Rischio (Drive-by Local CSRF):** Se l'utente visita con il proprio browser una pagina web malevola contenente uno script JavaScript in background, tale script può inviare richieste cross-origin a `http://127.0.0.1:8082/api/stop-model` o `/api/start-model`, manipolando il server GPU dell'utente all'insaputa di quest'ultimo.

4. **Validazione dei Parametri Insufficiente e Rischio Denial of Service (DoS)**:
   - In `/api/start-model`, parametri come `ctx` (dimensione del contesto), `ngl` (strati GPU) e `port` non subiscono controlli di limite superiore:
     ```python
     ctx = int(body.get("ctx", 131072))
     ```
   - L'invio di un valore non controllato (es. `ctx=99999999`) causa l'immediata saturazione della VRAM e il crash del driver AMD ROCm HIP (`amdgpu` kernel panic o crash di sistema).

5. **La Fallacia del "Perimetro Unico Tailscale"**:
   - Assumere che Tailscale costituisca una barriera autosufficiente è un errore architetturale:
     * Altri dispositivi all'interno della stessa Tailnet (es. server di colleghi, nodi di backup, smartphone registrati) hanno libero accesso alla porta 8082.
     * I nodi condivisi tramite le funzionalità "Tailscale Share" avrebbero accesso di livello amministrativo alla GPU.
     * I processi locali e i subagent in esecuzione sulla macchina stessa non transitano dall'interfaccia Tailscale e aggirano qualsiasi regola basata sulla rete remota.

---

### 3.2 Piano di Hardening del Server Manager (:8082)

Per mettere in sicurezza il control plane senza compromettere l'usabilità da parte della GUI e degli script remoti, viene definito il seguente schema di protezione:

```mermaid
flowchart TD
    Client["Client (GUI / Little-Coder CLI / Remote Script)"]
    
    subgraph HostFirewall["Host Defense Layer (UFW / iptables)"]
        FW["Allow ONLY tailscale0 & lo; Drop eth0/wlan0"]
    end
    
    subgraph ManagerServer["Hardened Server Manager (:8082)"]
        AuthFilter["Token Filter: X-Manager-Token / Bearer"]
        CORSFilter["Strict CORS: Only Localhost / GUI Origin"]
        InputValidator["Param Clamp: ctx <= 262144, port in [8085, 8090]"]
        CoreExec["Safe Subprocess Execution (Pre-configured Presets)"]
    end

    Client --> FW
    FW --> AuthFilter
    AuthFilter -- Valid Token --> CORSFilter
    AuthFilter -- Missing/Invalid Token --> Reject401["401 Unauthorized"]
    CORSFilter --> InputValidator
    InputValidator --> CoreExec
```

#### Interventi Tecnici Specifici

1. **Binding Esplicito su Interfacce Sicure**:
   Modificare l'avvio del server per eseguire il bind sull'indirizzo Tailscale e su `127.0.0.1`, escludendo `0.0.0.0`:
   ```python
   # Binding selettivo o configurabile
   TARGET_HOST = os.environ.get("MANAGER_BIND_HOST", "127.0.0.1")
   ```

2. **Autenticazione via Pre-Shared Key (Bearer Token)**:
   - All'avvio, il manager genera o legge un token ad alta entropia da `~/.config/little-coder/manager_token.key` (con permessi restrittivi `chmod 600`).
   - Tutte le richieste GET/POST devono fornire l'header:
     `Authorization: Bearer <TOKEN>` oppure `X-Manager-Token: <TOKEN>`.
   - In caso di assenza o discrepanza, il server risponde immediatamente con codice HTTP 401 Unauthorized.
   - `little_coder_gui.py` e gli script client leggono lo stesso file di configurazione in modo automatico e trasparente per l'utente.

3. **CORS Restrittivo e Anti-CSRF**:
   - Rimuovere `Access-Control-Allow-Origin: *`.
   - Se il client è la GUI desktop nativa o la CLI, non invia header `Origin` web; accettare le richieste senza Origin e rifiutare richieste provenienti da domini terzi (`http://`, `https://` esterni).

4. **Sanitizzazione e Bounding dei Parametri (Input Clamping)**:
   - Verificare che `port` appartenga esclusivamente a una whitelist di porte assegnate (es. 8085 per lo slot primario, 8090 per il modello di memoria).
   - Limitare rigidamente `ctx`:
     ```python
     MAX_SAFE_CTX = 262144
     ctx = min(max(int(body.get("ctx", 131072)), 4096), MAX_SAFE_CTX)
     ```
   - Impedire path traversal nei nomi dei file modello: consentire solo modelli censiti nell'elenco pre-indicizzato o file all'interno delle directory autorizzate (`~/.lmstudio/models/`, `~/Documenti/`, `~/local-ai/models/`).

5. **Regole Firewall per Host Linux (UFW)**:
   Configurazione da applicare a livello di sistema operativo per garantire difesa in profondità:
   ```bash
   # Blocca l'accesso a 8082 da interfacce pubbliche/locali generiche
   sudo ufw deny 8082/tcp
   # Consente il traffico esclusivamente dall'interfaccia Tailscale
   sudo ufw allow in on tailscale0 to any port 8082 proto tcp
   ```

---

### 3.3 Modello di Permessi MCP e Isolamento Subagent

Attualmente, qualsiasi subagent o tool invocato eredita il set completo di permessi e variabili d'ambiente del processo genitore. Per proteggere file critici di configurazione, token segreti e prevenire modifiche distruttive accidentali, viene formalizzata la seguente matrice di permessi basata sul principio del minimo privilegio (Least Privilege):

#### Matrice di Permessi per Ruolo

| Ruolo Agente | Permesso Read-Only (Codice & Docs) | Permesso Write/Mutation (File System) | Accesso Browser | Accesso Shell / Comandi | Gestione Modelli (:8082) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Planner / Architect** | ✅ Abilitato (`read_file`, `repo_map`, `codegraph`) | ❌ Disabilitato | ❌ Disabilitato | ❌ Disabilitato | ❌ Disabilitato |
| **Developer / Coder** | ✅ Abilitato | ✅ Limitato a `$WORKSPACE_DIR` (`write_file`, `edit_file`) | ❌ Disabilitato | ✅ Limitato a test e build locali | ❌ Disabilitato |
| **Tester / E2E** | ✅ Abilitato | ❌ Disabilitato (eccetto file di test in `tests/`) | ✅ Abilitato (`UnifiedBrowser`) | ✅ Abilitato (esecuzione suite test) | ❌ Disabilitato |
| **Critic** | ✅ Abilitato | ❌ Disabilitato (nessuna modifica al codice) | ✅ Abilitato (`browser_screenshot`, `browser_errors`) | ✅ Solo esecuzione test di verifica | ❌ Disabilitato |
| **Autodidatta (Memory)** | ✅ Abilitato | ✅ Solo append in `memory/` / knowledge store | ❌ Disabilitato | ❌ Disabilitato | ❌ Disabilitato |

#### Protezione dei Segreti e Sanitizzazione dell'Ambiente

Quando un subagent viene lanciato (es. worker subordinati, task di ricerca web GAIA, o runner di benchmark):

1. **Sanitizzazione delle Variabili d'Ambiente:**
   Le variabili sensibili non pertinenti al compito vengono filtrate prima del fork/spawn del processo figlio:
   ```python
   FORBIDDEN_ENV_KEYS = {
       "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
       "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
       "TAILSCALE_AUTH_KEY", "SSH_AUTH_SOCK",
       "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN"
   }
   clean_env = {k: v for k, v in os.environ.items() if k not in FORBIDDEN_ENV_KEYS}
   ```

2. **Confinamento del File System (Workspace Jail):**
   - Qualsiasi tool di scrittura (`write_file`, `edit_file`) verifica che il percorso target risolto si trovi rigorosamente all'interno della cartella di lavoro radice del progetto:
     ```python
     target_path = os.path.realpath(requested_path)
     workspace_root = os.path.realpath(current_workspace)
     if not target_path.startswith(workspace_root + os.sep) and target_path != workspace_root:
         raise PermissionError("Accesso negato: tentativo di scrittura al di fuori dell'area di lavoro.")
     ```
   - È vietata in modo assoluto la scrittura verso file di sistema o profili utente (`~/.ssh`, `~/.bashrc`, `/etc`, ecc.).

---

## Capitolo 4: Piano di Realizzazione e Roadmap

### 4.1 Fasi di Implementazione

```mermaid
gantt
    title Roadmap di Implementazione Tool Unifier
    dateFormat  YYYY-MM-DD
    section Fase 1: Browser Unification
    Unificazione codice browser (.pi/extensions/browser/)     :2026-11-24, 2d
    Fix Wrapper Playwright Node v24 (/root/.../run-mcp.sh)    :2026-11-25, 1d
    Test di conformità Critic & Anti-Blind WebGL              :2026-11-26, 2d
    section Fase 2: Fast3-Bench
    Creazione repository e moduli Fast3                       :2026-11-27, 2d
    Iniezione deterministica dei 3 bug industriali           :2026-11-29, 1d
    Script di reset atomico e integrazione con Little Coder   :2026-11-30, 1d
    Validazione tempi ciclo (< 3 minuti)                      :2026-12-01, 1d
    section Fase 3: Sicurezza & Guardrail
    Hardening llm_server_manager.py (Token, CORS, Binding)    :2026-12-02, 2d
    Aggiornamento little_coder_gui.py per Bearer Token        :2026-12-03, 1d
    Implementazione Workspace Jail e Role Whitelist           :2026-12-04, 2d
```

### 4.2 Matrice di Priorità e Impatto

| ID | Attività | Priorità | File Coinvolti | Impatto Atteso |
| :--- | :--- | :--- | :--- | :--- |
| **ACT-01** | **Unificazione Browser Toolkit** | **P0** | `.pi/extensions/browser/index.ts`, `browser-extract-retention/` | Risparmio immediato di ~3.500 token di schema; eliminazione dei conflitti di processo e stabilità per il Critic |
| **ACT-02** | **Risoluzione Crash Node v24 Playwright MCP** | **P0** | `/root/.local/share/llama-playwright-mcp/run-playwright-mcp.sh` | Ripristino del funzionamento del server Playwright MCP con puntamento a Node v24 |
| **ACT-03** | **Rilascio Testbed "Fast3-Bench"** | **P1** | `benchmarks/fast3_bench/` (nuova directory), `reset_testbed.py` | Riduzione del tempo di benchmark da 60 min a 3 min per iterazione di ottimizzazione |
| **ACT-04** | **Autenticazione e Bounding su Porta 8082** | **P1** | `tools/server/llm_server_manager.py`, `tools/gui/little_coder_gui.py` | Protezione da DoS, blocco accessi non autorizzati e CSRF |
| **ACT-05** | **Permessi per Ruolo e Sanitizzazione Env** | **P2** | `.pi/extensions/` core dispatching, `little_coder_agent.py` | Isolamento dei subagent e tutela delle chiavi di produzione |

---

## Conclusione

L'attuazione delle proposte delineate in questo documento trasforma il layer degli strumenti di Little Coder da una collezione di utility eterogenee e parzialmente ridondanti in una piattaforma integrata, ad altissima efficienza di token e protetta da standard di sicurezza moderni. L'introduzione di **Fast3-Bench** permetterà al team di accelerare di oltre 20 volte la frequenza di sperimentazione delle ottimizzazioni LLM (speculative decoding, contesti allargati a 256k, architetture di memoria), preservando la piena capacità di collaudo e supervisione del **Critic**.
