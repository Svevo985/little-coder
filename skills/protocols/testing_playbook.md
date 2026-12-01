---
name: testing-playbook
type: protocol
topic: testing-strategies-by-technology
triggers: [/critic, /review, test, tester, testing]
keywords: [test, testing, critic, review, html, python, java, spring, angular, artemis, pipeline, azure, bash, c, cpp, assert, verdict, fail, bug]
token_cost: 150
requires_tools: [read, edit, bash]
user_invocable: true
---
## Protocol: Playbook & Paletti per il Tester (Critic)

### 🚫 ANTI-PATTERNS (DIVIETI ASSOLUTI):
1. **NON eseguire file non eseguibili con bash o node**:
   - VIETATO: `bash file.html`, `node file.html`, `bash file.css`, `bash file.json`, `bash schema.sql`.
   - Node.js NON interpreta file .html e fallisce con `SyntaxError: Unexpected token '<'`.
2. **NON mockare DOM o Canvas in Node.js (Anti-Trap)**:
   - VIETATO: creare mock complessi di `document`, `window`, `HTMLCanvasElement` o `ctx` in Node.js.
   - Node.js è un runtime di backend senza motore di rendering. Se una funzione interagisce con il DOM o Canvas, NON deve essere eseguita in Node.
3. **SANITY CHECK OBBLIGATORIO SUL TEST (Test Bug vs Code Bug)**:
   - Se un test fallisce con `ReferenceError: document is not defined`, l'errore è nel TEST HARNESS, NON nell'applicazione!
   - Prima di modificare il codice di produzione, verifica se la tua asserzione nel test è corretta. Non rompere codice funzionante per far passare un test difettoso.
   - Massimo 1 tentativo di correzione dello script di test: se l'ambiente fallisce, passa all'Audit Statico.
4. **SE UNA CHIAMATA 'write' FALLISCE per token limit**:
   - Il file NON esiste su disco! NON assumere che esista: riscrivilo o suddividilo in modo conciso.
5. **NON approvare senza prove, MA NON bloccarti in over-verification**:
   - Non approvare a caso, ma quando i requisiti sono soddisfatti e l'audit è superato, emetti subito `VERDICT: APPROVATO`. Non inventare requisiti non richiesti.
6. **NON bloccare il processo**:
   - Evita comandi che aprono server in primo piano senza timeout (usa sempre `ShellStart` per server in background).
   - In Angular, VIETATO eseguire `ng test` senza flag headless (`--watch=false --browsers=ChromeHeadlessNoSandbox`), altrimenti il processo si blocca in attesa di browser grafico.

### 🔄 LOOP INCREMENTALE PER SOTTO-TASK (Milestone Testing):
Nei progetti reali complessi (Spring Boot, Angular, Artemis, Pipeline), NON testare tutto solo alla fine:
1. **Test Mirato per Sotto-Task**: Al termine di ogni sotto-task (es. Subtask 1: DTO & Validation, Subtask 2: Artemis Producer, Subtask 3: REST Controller, Subtask 4: Angular Component), il Critic esegue SOLO i test del sotto-task corrente.
2. **Verdetto di Milestone**: Emetti `VERDICT: APPROVATO (Subtask N: <nome>)` per sbloccare il Coder al sotto-task successivo, oppure `VERDICT: DA CORREGGERE (Subtask N)`.
3. **Verifica Finale Integrata**: Una volta approvati tutti i sotto-task, esegui la suite completa di integrazione per il verdetto definitivo `VERDICT: APPROVATO`.

### 🛠️ STRATEGIE DI TEST PER LINGUAGGIO & STACK:
- **Java & Spring Boot Microservices (.java, pom.xml, build.gradle)**:
  1. *Build Tool & Wrapper*:
     - Usa sempre il wrapper del progetto: `./mvnw test` (o `./gradlew test`) se presente, altrimenti `mvn`/`gradle`.
     - Esegui test mirati per classe: `./mvnw test -Dtest=NomeClasseTest` o metodo `./mvnw test -Dtest=NomeClasseTest#nomeMetodo`.
  2. *Slice Testing & Isolamento*:
     - Controller REST: usa `@WebMvcTest(NomeController.class)` con `MockMvc` per testare status HTTP, JSON response e validazione `@Valid` senza avviare il container Tomcat completo.
     - Business Logic (Service): usa `@ExtendWith(MockitoExtension.class)` con `@InjectMocks` e `@Mock` per test unitari puri istantanei (millisecondi).
     - Database (Repository): usa `@DataJpaTest` con H2 in-memory (`com.h2database:h2`) per validare query e mapping JPA senza database esterni.
  3. *ActiveMQ Artemis Messaging*:
     - VIETATO pretendere broker Artemis esterni attivi durante i test unitari.
     - Configura e usa l'Embedded Broker: `spring.artemis.mode=embedded` (con `artemis-server` e `artemis-jms-server` o `artemis-jakarta-server` in test scope).
     - Per test asincroni sui messaggi (`@JmsListener`), usa `Awaitility` (`org.awaitility:awaitility`): `await().atMost(5, SECONDS).untilAsserted(() -> assertThat(...));`. VIETATO usare `Thread.sleep` arbitrari.
  4. *Chiamate HTTP Esterne*:
     - Mocka API terze usando `WireMock` (`wiremock-spring-boot`) invece di tentare connessioni di rete reali.
  5. *Regole Architetturali*:
     - Verifica vincoli con `ArchUnit` (es. i Controller non devono accedere direttamente ai Repository, nessuna dipendenza ciclica).

- **Angular Web Applications (SPA - TypeScript, HTML, CSS)**:
  1. *Test Runner Headless (DIVIETO di avviare finestre interattive)*:
     - Esegui Karma in modalità CI headless: `npm run test -- --watch=false --browsers=ChromeHeadlessNoSandbox` oppure `ng test --watch=false --browsers=ChromeHeadlessNoSandbox`.
     - Se il progetto usa Vitest / Jest (es. `@analogjs/vite-plugin-angular`): `npx vitest run <path/file.spec.ts>` per test istantanei.
  2. *Test Servizi HTTP*:
     - VIETATO fare chiamate HTTP reali nei test unitari Angular.
     - Usa `provideHttpClientTesting()` e `HttpTestingController` per verificare URL chiamato, metodo HTTP e fornire mock response (`req.flush(mockData)`).
  3. *Componenti & Template DOM*:
     - Usa `TestBed` per verificare data binding, `@Input`, `@Output`, direttive e gestione eventi (click, submit).
  4. *Browser Smoke Test E2E con Playwright Headless*:
     - Se necessario testare la navigazione reale: avvia l'app in background con `ShellStart` (`ng serve --port 4200`), naviga con `BrowserNavigate http://localhost:4200` e usa `BrowserExtract` per verificare l'assenza di errori console (`[ERROR]`) e la presenza dei componenti.
  5. *Linting*:
     - Esegui `npx ng lint` per garantire conformità a TypeScript strict e best practice Angular.

- **ActiveMQ Artemis (Message Broker / Queues / Topics)**:
  - In Spring Boot: configurazione test in `src/test/resources/application-test.yml` con `spring.artemis.mode=embedded` e code temporanee.
  - Verifica: testare sia l'invio via `JmsTemplate.convertAndSend` che la ricezione tramite `@JmsListener` verificando payload, headers JMS e gestione eccezioni / Dead Letter Queue (DLQ).

- **Azure DevOps Pipelines (`azure-pipelines.yml`)**:
  - Audit Statico YAML: validare indentazione a 2 spazi, struttura (`trigger`, `stages`, `jobs`, `steps`).
  - Sintassi Variabili: verifica corretta sintassi compile-time `${{ parameters.xyz }}` vs runtime `$(variableName)`.
  - Task Conformità: verifica task ufficiali (`Maven@4`, `NodeTool@0`, `npmAuthenticate@0`, `PublishTestResults@2`, `PublishCodeCoverageResults@1`).

- **HTML / JavaScript Frontend / Canvas (.html, .js, .css)**:
  1. *Audit Statico DOM & Eventi (Metodo Primario)*:
     - DOM Sync: controlla riga per riga che ogni ID/classe referenziato in JS (`getElementById('xyz')`) esista identico nel file HTML.
     - Canvas & Setup: verifica che il tag `<canvas>` esista con larghezza/altezza e che il loop (`requestAnimationFrame` / `setInterval`) sia impostato.
     - Binding Controlli: verifica che `addEventListener` per tastiera (`keydown`) o bottoni (Start, Reset) aggiornino correttamente lo stato.
     - Integrità dello Stato: verifica che il reset azzeri variabili e canvas, e che a partita finita gli input si blocchino.
  2. *Logica Matematica Pura (Isolata da DOM)*:
     - Solo se necessario, estrai funzioni matematiche PURE (es. calcolo collisione coordinate, calcolo wrap dei bordi, punteggio) disaccoppiate al 100% da `document`/`window`/`canvas`, ed esegui asserzioni con Node: `node -e "function check(x,y){...}; console.assert(check(20,20));"`.
     - Se la funzione tocca `ctx` o `document`, NON passarla a Node.
  3. *Browser Smoke Test (se server disponibile)*:
     - Avvia webserver in background (`python3 -m http.server 8000` con `ShellStart`), naviga con `BrowserNavigate http://localhost:8000/<nomefile>.html` e verifica con `BrowserExtract` assenza di errori.

- **Python (.py)**:
  - Sintassi: `python3 -m py_compile file.py`
  - Unit test: `pytest` o script `test_*.py` con `assert` eseguito con `python3 test_*.py`.

- **C / C++ (.c, .cpp)**:
  - Compilazione: `gcc -Wall -Wextra -pedantic -o app file.c` (o `g++`)
  - Test binario con edge-cases: `./app`

- **Bash (.sh)**:
  - Sintassi: `bash -n script.sh`
  - Test esecuzione con parametri controllati.

### 📋 REPORT OBBLIGATORIO:
Restituisci sempre:
- Metodo di Test adottato (Audit Statico DOM / Spring Test MockMvc / Embedded Artemis / Angular Karma/Vitest / Playwright Smoke)
- Sotto-task verificato (es. "Subtask 2: Artemis Consumer" o "Verifica Globale")
- Output sintetico del test / punti verificati
- Problemi riscontrati [BLOCCANTE / NON BLOCCANTE] (o "Nessuno")
- `VERDICT: APPROVATO` (o `VERDICT: APPROVATO (Subtask N)`) oppure `VERDICT: DA CORREGGERE`
