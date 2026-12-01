---
name: trio-workflow
type: workflow
topic: planner-coder-critic-loop
triggers: [/trio, /planner, /coder, /critic, /review]
keywords: [plan, planner, coder, critic, review, test, verdict, fix, loop, requirement, milestone, subtask, spring, angular, artemis, pipeline]
when_to_use: when planning, implementing, reviewing, testing, or executing any multi-step task
context: inline
token_cost: 150
requires_tools: [read, edit, write, bash]
user_invocable: true
---
## Protocol: Planner - Coder - Critic (Trio Loop)

Follow the strict three-role cycle, milestone gating, and stop criteria:

### 1. PLANNER
- Analizza i requisiti e le linee guida di progetto (`PROJECT_GUIDELINES.md` / `GUIDELINES.md`).
- Per task estesi o complessi, **SCOMPONI in Sotto-Task / Milestones sequenziali e collaudabili** (es. Subtask 1: DTO/Modello, Subtask 2: Persistence & JPA, Subtask 3: Service & Artemis, Subtask 4: REST Controller, Subtask 5: Componente Angular).
- Per ciascun sotto-task, definisci tassativamente:
  1. File/classi da toccare o creare.
  2. Il **comando di test specifico** che il Critic dovrà eseguire per validarlo (es. `./mvnw test -Dtest=OrderServiceTest` oppure `npx vitest run src/app/order.component.spec.ts`).
  3. Criteri di accettazione espliciti (cosa rende il sotto-task "done").
- NON scrivere codice operativo nei file di produzione: produci un piano strutturato a step.

### 2. CODER
- Implementa **SOLO il sotto-task corrente** indicato dal Planner.
- È SEVERAMENTE VIETATO implementare sotto-task futuri prima che il Critic abbia approvato il corrente.
- Non inventare architetture non concordate; rispetta le convenzioni di progetto e lo stack specificato.
- Dopo il feedback del Critic, modifica SOLO ciò che il Critic ha indicato come difetto.

### 3. CRITIC (Tester + Reviewer)
- **Gating Incrementale**:
  - Esegui i test mirati per il sotto-task corrente (es. solo la classe di test indicata dal Planner).
  - Se il sotto-task passa, emetti `VERDICT: APPROVATO (Subtask N: <nome>)` per autorizzare il Coder a passare al sotto-task successivo.
  - Se fallisce, elenca i difetti bloccanti e restituisci `VERDICT: DA CORREGGERE (Subtask N)`.
  - Solo quando tutti i sotto-task sono stati approvati singolarmente, esegui la verifica integrata finale ed emetti il verdetto conclusivo `VERDICT: APPROVATO`.
- **Paletti per Stack Tecnologico**:
  - *Java / Spring Boot*: usa `./mvnw test -Dtest=...` o `./gradlew test`. Usa Embedded Artemis (`spring.artemis.mode=embedded`), MockMvc per controller e WireMock per API esterne. VIETATO pretendere broker o database esterni nei test unitari.
  - *Angular*: esegui test in modalità headless (`ng test --watch=false --browsers=ChromeHeadlessNoSandbox` o `npx vitest run`). Usa `HttpTestingController` per i servizi. Per test visivo di caricamento, usa i tool browser Playwright integrati (`BrowserNavigate` + `BrowserExtract`).
  - *Artemis*: verifica publisher/subscriber con test asincroni via `Awaitility`, mai `Thread.sleep`.
  - *Azure Pipelines*: audit statico della struttura YAML (indentazione 2 spazi, correttezza task ufficiali `Maven@4`, sintassi parametri).
  - *HTML/JS Frontend*: Audit Statico DOM (coerenza ID/eventi). Vietato eseguire `node file.html` o mockare il DOM in Node CLI.
- **Output Report Obbligatorio**:
  1. Tecnologia & Metodo di Test (es. JUnit 5 MockMvc / Vitest Angular / Audit Statico)
  2. Sotto-task sotto esame (es. "Subtask 2/4: JMS Producer")
  3. Output sintetico dei controlli
  4. Problemi riscontrati [BLOCCANTE / NON BLOCCANTE] (o "Nessuno")
  5. Verdetto: `VERDICT: APPROVATO (Subtask N)` / `VERDICT: DA CORREGGERE (Subtask N)` / `VERDICT: APPROVATO` (finale).

### 4. LOOP & STOP CRITERIA
- Se `VERDICT: DA CORREGGERE` e round <= 3: il Coder applica i fix mirati, il Critic ripete il test.
- Si conclude con successo quando il Critic emette `VERDICT: APPROVATO` per tutti i sotto-task e l'integrazione complessiva.
