# 📚 LITTLE-CODER — MASTER SKILLS & TOOL CATALOG UNIFICATO
> **Versione**: 2.0 (Consolidata e Completa)  
> **Caricamento**: Automatico all'avvio dell'harness di Little-Coder  
> **Obiettivo**: Raccogliere in un unico file organico tutte le skills operative, i tool disponibili, i protocolli e ogni singolo miglioramento architetturale introdotto finora, con spiegazione dettagliata del perché e dei casi d'uso.  
> **Linee Guida di Progetto Dinamiche**: Le regole specifiche del singolo repository/progetto (es. modelli dati DBA, contratti REST, logiche di business) vengono caricate separatamente e dinamicamente tramite `--guidelines <file>` o `PROJECT_GUIDELINES.md`.

---

## 📑 INDICE GENERALE
1. [Architettura e Invarianti di Runtime Fondamentali](#1-architettura-e-invarianti-di-runtime-fondamentali)
2. [Tool di Manipolazione File: read, edit, write](#2-tool-di-manipolazione-file-read-edit-write)
3. [Tool di Esecuzione Shell e Processi: bash, ShellStart, ShellSession](#3-tool-di-esecuzione-shell-e-processi-bash-shellstart-shellsession)
4. [Tool di Ricerca e Ispezione Repository: glob, grep](#4-tool-di-ricerca-e-ispezione-repository-glob-grep)
5. [Tool di Navigazione Web e Ricerca Esterna: websearch, webfetch](#5-tool-di-navigazione-web-e-ricerca-esterna-websearch-webfetch)
6. [Tool di Automazione Browser e Test Visivo End-to-End: Playwright Tools](#6-tool-di-automazione-browser-e-test-visivo-end-to-end-playwright-tools)
7. [Tool di Ricerca Parallela e Delegazione: dispatch](#7-tool-di-ricerca-parallela-e-delegazione-dispatch)
8. [Linee Guida Dinamiche di Progetto: Dynamic Project Guidelines](#8-linee-guida-dinamiche-di-progetto-dynamic-project-guidelines)
9. [Rendering Grafico Diagrammi PlantUML e Mermaid: diagram-renderer](#9-rendering-grafico-diagrammi-plantuml-e-mermaid-diagram-renderer)
10. [Metodologia Trio Workflow: Planner -> Coder -> Critic](#10-metodologia-trio-workflow-planner---coder---critic)
11. [Testing Playbook e Divieto della Falsa Sicurezza da Build Verde](#11-testing-playbook-e-divieto-della-falsa-sicurezza-da-build-verde)
12. [Gestione della Memoria Operativa e Compattazione Intelligente](#12-gestione-della-memoria-operativa-e-compattazione-intelligente)
13. [Sonde di Osservabilità e Diagnostica: Tool KO e Rimpalli](#13-sonde-di-osservabilit%C3%A0-e-diagnostica-tool-ko-e-rimpalli)
14. [Pipeline Sviluppo Giochi 3D (Three.js / Babylon.js) & Anti-Blind Critic](#18-pipeline-sviluppo-giochi-3d-threejs--babylonjs--anti-blind-critic)
15. [Architettura a 5 Ruoli & Router Dispatcher: Code Dev, Docs Gen, Analysis Audit, Quick Query](#19-architettura-a-5-ruoli--router-dispatcher)
16. [Ruolo Autodidatta & Meta-Apprendimento Continuo: Schede Operative Few-Shot e Reset Sonde](#20-ruolo-autodidatta--meta-apprendimento-continuo)
17. [Protocollo di Risoluzione e Validazione Iterativa (SDLC Autonomo e Agnostico)](#17-protocollo-di-risoluzione-e-validazione-iterativa-sdlc-autonomo-e-agnostico)

---

## 1. Architettura e Invarianti di Runtime Fondamentali

### Invariante 1: Regola di Pietra sui Modelli Compatti (No Whole-File Rewrite)
<!-- SCOPO: Impedire allucinazioni, regressioni e distruzione di codice funzionante -->
<!-- PERCHÉ È STATO INTRODOTTO: I modelli LLM compatti (7B, 14B, 32B) non hanno la capacità autoregressiva di rigenerare fedelmente file complessi da centinaia di righe. Quando tentano di riscrivere l'intero file, omettono metodi, alterano l'indentazione o esauriscono il max_output_tokens, lasciando il file troncato o corrotto. -->
- **Regola Tassativa**: NON tentare MAI di riscrivere un intero file esistente — né con `write`, né tramite redirezione shell (`> file`), né passando l'intero contenuto in `edit` (`oldText` / `newText`).
- **Azione Obbligatoria**: Usare ESCLUSIVAMENTE `edit` per modifiche chirurgiche mirate di massimo 10–30 righe per blocco.

### Invariante 2: Divieto Assoluto di Edit No-Op (`oldText !== newText`)
<!-- SCOPO: Prevenire chiamate a vuoto che bruciano turni e budget -->
<!-- PERCHÉ È STATO INTRODOTTO: I modelli tendono a richiamare edit senza modificare il testo quando sono incerti, generando cicli infiniti di no-op. L'estensione di guardia blocca a livello kernel ogni chiamata dove oldText == newText. -->
- `oldText` e `newText` devono essere SEMPRE diversi.

### Invariante 3: Regola del Contesto a Riga Intera (No Single-Word Replacement)
<!-- SCOPO: Evitare trappole di ripetizione autoregressiva dei token compatti -->
<!-- PERCHÉ È STATO INTRODOTTO: Sostituire parole isolate di 4-8 caratteri (es. `oldText: "CHIIUSO"`, `newText: "CHIUSO"`) causa allucinazioni sintattiche e perdita di contesto indentativo. -->
- Includere SEMPRE l'istruzione completa o l'intera riga con gli spazi di indentazione originali.

### Invariante 4: Governance Git (Divieto di Commit e Push Autonomo)
<!-- SCOPO: Evitare inquinamento della storia di versione o merge arbitrari -->
<!-- PERCHÉ È STATO INTRODOTTO: L'agente deve verificare e mostrare il diff all'utente umano, senza mai fare commit o push non autorizzati. -->
- È severamente vietato all'agente eseguire in autonomia `git commit`, `git push`, `git merge`, `git tag`. Mostrare sempre `git status` e `git diff` e attendere istruzioni esplicite dell'utente.

### Invariante 5: Divieto Assoluto di Redirezione Shell (`>`, `>>`) e Scrittura File via Shell
<!-- SCOPO: Evitare scritture non monitorate, corruzione di file e bypass della whitelist di sicurezza -->
<!-- PERCHÉ È STATO INTRODOTTO: La shell whitelist rifiuta categoricamente qualsiasi comando contenente '>' o '>>' (es. `sed ... > file`, `echo ... > file`, `cat << 'EOF' > file`). Il tentativo genera l'errore: "shell whitelist: this command writes to ... via shell redirection. Use the Write tool for a new file, or Edit for an existing one — do not redirect into files." -->
- **Regola Tassativa**: MAI usare la shell per creare o sovrascrivere file.
- **Azione Obbligatoria**:
  - Per creare NUOVI file (inclusi file temporanei o script di test): usare ESCLUSIVAMENTE il tool nativo `write`.
  - Per modificare file esistenti: usare ESCLUSIVAMENTE il tool nativo `edit`.

### Invariante 6: Divieto di Process Substitution (`<(...)`) e Codice Inline negli Interpreti (`node -e`, `python -c`)
<!-- SCOPO: Evitare errori di esecuzione shell e violazioni della whitelist di sicurezza -->
<!-- PERCHÉ È STATO INTRODOTTO:
  1. La whitelist consente di eseguire SCRIPT su file ('node script.mjs', 'python script.py'), ma blocca codice arbitrario inline passato come argomento da riga di comando ('node -e "..."', 'python -c "..."').
  2. La process substitution bash '<(...)' genera un file descriptor anonimo '/proc/$PID/fd/pipe:*' che fallisce con 'ENOENT: no such file or directory' quando aperto da Node.js o altri interpreti. -->
- **Regola Tassativa**:
  - MAI invocare `node -e` o `python -c`.
  - MAI usare process substitution `<(comando)`.
- **Azione Obbligatoria**:
  - Se è necessario eseguire uno script di verifica dinamica: (1) crearlo come file discreto con `write` (es. `check_syntax.mjs`), (2) eseguirlo con `bash` (`node check_syntax.mjs`), (3) rimuoverlo al termine (`rm check_syntax.mjs`).

### Invariante 7: Gestione Collisioni su `write` e Protocollo File Temporanei
<!-- SCOPO: Prevenire il rifiuto "Write refused — file already exists" -->
<!-- PERCHÉ È STATO INTRODOTTO: Il tool 'write' rifiuta SEMPRE la creazione se il percorso esiste già su disco (anche se risiede in /tmp/ o è un residuo di un tentativo precedente). -->
- **Regola Tassativa**: Se ricevi "Write refused — file already exists", NON riprovare con `write` sullo stesso percorso e NON tentare la redirezione shell.
- **Azione Obbligatoria**: Se il file esiste già e devi aggiornarlo, usa `edit`. Se stavi creando uno script temporaneo in `/tmp/`, rimuovi il vecchio file con `rm -f /tmp/...` prima di chiamare `write`, oppure usa un percorso univoco con timestamp.

### Invariante 8: Percorsi Relativi Obbligatori (Anti-Drift Convoluzionale dei Token)
<!-- SCOPO: Azzerare i fallimenti ENOENT causati da deriva ortografica su percorsi lunghi -->
<!-- PERCHÉ È STATO INTRODOTTO: I modelli locali possono derivare caratteri su percorsi assoluti lunghi o con caratteri speciali e spazi. -->
- **Regola Tassativa**: Non usare MAI percorsi assoluti. Inizia SEMPRE con `./` o `src/` (es. `src/main/java/...`, `src/test/java/...`).
- **Divieto Assoluto di Spazi nei Package**: I percorsi di package Java e cartelle non contengono MAI spazi (es. `org/example/service`, MAI `org/Example Service/`).
- **Verifica Preventiva con Glob**: Prima di chiamare `read`, `edit`, `write` o `ls`, individuare SEMPRE i file reali tramite `glob` o `find`. Non indovinare MAI percorsi o nomi di file a memoria.
- **Recovery su ENOENT**: Se un tool restituisce "No such file or directory", eseguire immediatamente `glob` o `find` per individuare la posizione reale invece di ritentare con un altro percorso inventato.
- **Azione Obbligatoria per il Planner**: Ispeziona il codice esclusivamente tramite percorsi relativi. Nello `SPEC_PACKET.json` passa al Developer SOLO percorsi verificati con `./src/...`. L'harness include `aa-path-healer` che ripara in tempo reale eventuali derive e allinea qualsiasi token errato al file reale presente su disco.

### Invariante 9: Auto-Healing delle Righe di Edit (Verbatim Exact Match)
<!-- SCOPO: Eliminare i loop causati da disallineamento di tab vs spazi o indentazione errata -->
- **Regola Tassativa**: Punta sempre a blocchi di modifica minimi e chirurgici (2–5 righe).
- **Protezione Kernel**: L'harness intercetta le chiamate ad `edit` tramite `aa-path-healer`: se il testo combacia riga per riga al netto degli spazi, il blocco viene automaticamente sostituito con l'estratto verbatim del file su disco, garantendo matching al 100% senza errori sintattici.

### Invariante 10: Modifiche Atomiche Incrementali (Massimo 1–2 File per Turno)
<!-- SCOPO: Evitare il troncamento della risposta per superamento del limite max output tokens (stopReason: length) e lo scarto dei tool call -->
<!-- PERCHÉ È STATO INTRODOTTO: Quando un LLM tenta di generare in un singolo turno le modifiche per troppi file contemporaneamente, esaurisce il budget di output (32k token) troncando a metà la sintassi JSON del tool edit. L'agente rifiuta la chiamata parziale per proteggere i sorgenti e deve rieseguirla. -->
- **Regola Tassativa**: In ogni turno di implementazione, il Coder/Developer DEVE modificare al massimo **1 o 2 file correlati**.
- **Procedura Obbligatoria**:
  1. Emettere la chiamata `edit` per il primo file (o massimo due).
  2. Attendere la conferma del tool result.
  3. Verificare compilazione o diagnostica (`javac`, `mvn`, `pytest`, `LspGetDiagnostics`).
  4. Passare ai file successivi nel turno seguente.
- È **SEVERAMENTE VIETATO** tentare di emettere in un'unica risposta le modifiche per l'intero piano di sviluppo.

---

## 2. Tool di Manipolazione File: read, edit, write

### 📄 Tool `read`
<!-- SCOPO DEL TOOL: Visualizzare il contenuto dei file su disco con numeri di riga (formato N\tline_content) -->
<!-- MIGLIORAMENTO ARCHITETTURALE: Implementata la protezione 'read-guard' per evitare overflow di contesto. Se un file supera la finestra, mostra le prime righe e suggerisce una lettura a range con limit e offset. -->
- **Quando usarlo**: Prima di ogni modifica con `edit` (regola read-first) e quando un edit fallisce per verificare CRLF e spazi reali.
- **Parametri**:
  - `path` (obbligatorio, stringa): percorso relativo o canonico del file (es. `src/main/java/...` o `./src/...`).
  - `limit` (opzionale, intero): numero massimo di righe da leggere.
  - `offset` (opzionale, intero): indice riga iniziale (0-indexed).
- **Esempio**:
  ```json
  {"name": "read", "input": {"path": "src/main/java/com/example/domain/Account.java", "offset": 40, "limit": 25}}
  ```

### ✏️ Tool `edit`
<!-- SCOPO DEL TOOL: Strumento predefinito e primario per applicare modifiche chirurgiche su qualsiasi file esistente -->
<!-- MIGLIORAMENTO ARCHITETTURALE:
  1. Protocollo Anti-Loop 3-Step: se il matching fallisce, divieto di retry identici; eseguire read mirato e riprovare con testo esatto a riga intera.
  2. Divieto Scripteria Esterna: vietato creare script temporanei Node.js o Python per sostituire stringhe. La discrepanza è solo spaziatura o CRLF Windows.
  3. Supporto modifiche multiple: array 'edits[]' per modificare sezioni distinte nella stessa chiamata senza toccare il codice intermedio.
-->
- **Quando usarlo**: Per qualsiasi fix, refactoring, aggiunta o correzione di codice su file già esistenti.
- **Parametri**:
  - `path` (obbligatorio, stringa): percorso del file (es. `src/main/java/...` o `./src/...`).
  - `edits` (obbligatorio, array di `{oldText: string, newText: string}`): blocchi da sostituire.
- **Regole Tassative**:
  - Includere 2-3 righe di contesto prima e dopo per garantire l'univocità nel file.
  - Per cancellare codice, impostare `newText: ""`.
  - Non sovrapporre blocchi in `edits[]`.
  - **Serializzazione Rigida delle Modifiche (1 Solo Blocco per Volta su Test e Componenti Complessi)**: Nei file di test (`.spec.ts`) o moduli sensibili, è VIETATO inviare array `edits[]` con più blocchi distanti: la prima sostituzione altera l'offset e i separatori di riga, facendo fallire i blocchi successivi con `Could not find edits[1]`. Inviare SEMPRE un singolo blocco atomico per volta, rileggendo con `read` mirato tra un blocco e il successivo.
  - **Zero-Retry Blind (Stop Assoluto ai Retry Identici)**: Al primo errore di matching ("String not found", "Could not find edits[N]"), stop immediato ai tentativi ciechi: è TASSATIVO eseguire subito un `read` mirato (5-15 righe con line numbers) per allineare spaziature reali e fine riga CRLF prima di riformulare.
- **Esempio**:
  ```json
  {
    "name": "edit",
    "input": {
      "path": "C:/progetto/src/OrderService.java",
      "edits": [
        {
          "oldText": "        int timeout = 5;\n        connect(timeout);",
          "newText": "        // Timeout esteso a 30s per gestire latenza di rete\n        int timeout = 30;\n        connect(timeout);"
        }
      ]
    }
  }
  ```

### 📝 Tool `write`
<!-- SCOPO DEL TOOL: Creazione esclusiva di NUOVI file da zero -->
<!-- MIGLIORAMENTO ARCHITETTURALE:
  1. Protezione 'write-guard': se il file esiste già su disco, la chiamata viene RIFIUTATA immediatamente con errore esplicito e indicazione di usare 'edit'. Previene la distruzione accidentale del codice preesistente.
  2. Rifiuto su file esistenti in /tmp: vale anche per la cartella temporanea. Se un file di test /tmp/harness.mjs esiste già da un turno precedente, 'write' rifiuterà la sovrascrittura.
-->
- **Quando usarlo**: SOLO ed ESCLUSIVAMENTE quando il file di destinazione NON esiste ancora nel filesystem.
- **Parametri**:
  - `path` (obbligatorio, stringa): percorso assoluto del nuovo file.
  - `content` (obbligatorio, stringa): contenuto completo iniziale del file.
- **Regole Tassative**:
  - Se ricevi "Write refused — file already exists", NON riprovare con write sullo stesso path: usa `edit`.
  - **DIVIETO ASSOLUTO DI FALLBACK SU SHELL REDIRECTION**: se `write` viene rifiutato, NON tentare di aggirare il blocco con `echo "..." > file` o `cat << 'EOF' > file` via `bash` (la whitelist bloccherà il comando).
  - **Gestione file temporanei**: se crei script in `/tmp/`, usa un nome univoco (es. `/tmp/test_${Date.now()}.mjs`) oppure esegui `rm -f /tmp/nome_file` con `bash` prima di chiamare `write`.

---

## 3. Tool di Esecuzione Shell e Processi: bash, ShellStart, ShellSession

### ⚡ Tool `bash` (Esecuzione Sincrona)
<!-- SCOPO DEL TOOL: Esecuzione di comandi shell rapidi con attesa dell'exit code e restituzione combinata di stdout e stderr -->
<!-- MIGLIORAMENTO ARCHITETTURALE E HOST WINDOWS / LINUX:
  1. DIVIETO REDIREZIONE SU FILE ('>', '>>'): La whitelist rifiuta la scrittura via shell. Creare file con 'write' e modificare con 'edit'.
  2. DIVIETO INTERPRETI INLINE ('node -e', 'python -c'): La whitelist consente l'esecuzione di script su file ('node script.mjs', 'python script.py'), ma blocca l'esecuzione di codice arbitrario inline passato come parametro.
  3. DIVIETO PROCESS SUBSTITUTION ('<(...) '): 'node --check <(...) ' fallisce con 'ENOENT /proc/fd/pipe:*'. Scrivere sempre lo script su file fisico.
  4. WORKFLOW UFFICIALE ESECUZIONE SCRIPT DI TEST:
     - Step 1: Creare il file con 'write' (es. /tmp/test_check.mjs).
     - Step 2: Eseguire con 'bash': node /tmp/test_check.mjs.
     - Step 3: Eliminare con 'bash': rm /tmp/test_check.mjs.
  5. Interprete Python Windows: l'eseguibile registrato è 'python', MAI 'python3' (che causa exit code 127 command not found).
  6. Percorsi con spazi: racchiudere sempre i path tra doppi apici ("...").
  7. Divieto 'sed -i': sed corrompe i file Windows CRLF; usare 'edit' nativo.
  8. Kill processi/porte: vietato 'kill -9' su Windows; usare il one-liner PowerShell:
     Stop-Process -Id (Get-NetTCPConnection -LocalPort <PORTA> -State Listen -ErrorAction SilentlyContinue).OwningProcess -Force
  9. Timeout: default 30s; usare timeout=120 o 300 per build Maven, installazioni npm, compilazioni.
  10. Sintassi PowerShell 5.1 (Desktop Windows standard):
     - DIVIETO OPERATORE TERNARIO: La sintassi '($ok ? "ON" : "OFF")' è supportata SOLO su PowerShell 7 (pwsh). Su PowerShell 5.1 fallisce con 'Token ? imprevisto'. Usare SEMPRE la forma 'if ($ok) { "ON" } else { "OFF" }'.
     - DIVIETO INTERPOLAZIONE CON DUE PUNTI: Sintassi come "Porta $x: ONLINE" fallisce con 'InvalidVariableReferenceWithDrive'. Usare SEMPRE le parentesi graffe: "Porta ${x}: ONLINE".
  11. Avvio Servizi senza dipendenza da Windows Terminal (wt.exe): Se lo script di avvio fallisce con exit code 3840, avviare i servizi con comandi PowerShell standard (Start-Process o ShellStart) senza invocare wt.exe.
  12. Navigazione Stateless e Divieto 'cd ../..': Ogni invocazione di bash è stateless e parte dalla root del workspace. È severamente vietato navigare a ritroso con 'cd ../..' o percorsi relativi incerti (causa 'No such file or directory'). Concatena sempre partendo dalla root: 'cd "sottocartella" && comando'.
  13. Divieto Assoluto di 'sed' e 'grep' Shell per Ispezione: Vietato invocare comandi Unix come 'sed' o 'grep' da bash per leggere file o cercare righe di codice. Usare SEMPRE i tool dedicati 'read' e 'grep' che non soffrono di problemi di escape, spazi e terminatori Windows CRLF.
  14. Prevenzione Typo nei Path Lunghi Windows: Quando si concatena 'cd "cartella" && comando', verificare preventivamente il path esatto (evitando refusi come "projeto" anziché "progetto" o cartelle tronche che causano 'No such file or directory' ed exit code 1/2). Usare percorsi verificati con glob/ls.
  15. Gestione Timeout Oracle (ORA-12170) e VPN INPS: Se uno script o una query su DB Oracle (es. 'oracle_query.py') restituisce 'ORA-12170: Timeout TCP connect di 20000ms', la VPN Check Point non è connessa. È SEVERAMENTE VIETATO ritentare query in loop sul DB: passare immediatamente alla consultazione dello schema DDL locale ('schema-oracle.sql'), delle entità JPA o del RAG documentale ('rag_query').
  16. Regola Bash Anti-Exit-Code (|| true): Comandi di ispezione condizionale come 'grep', 'diff' o 'git diff' escono con codice di errore 1 se non rilevano corrispondenze. Se concatenati con '&&' a una catena di comandi, causano il fallimento dell'intero comando bash. Aggiungere SEMPRE '|| true' al termine di comandi di ispezione o verifica (es. 'grep -rn "pattern" src/ || true').
  17. Divieto Assoluto di Redirect Shell su Directory Esterne (/tmp): I controlli di sicurezza e sandboxing rifiutano i comandi contenenti reindirizzamenti verso '/tmp' o percorsi esterni al workspace. Salvare file temporanei esclusivamente in percorsi relativi locali ('target/', 'logs/', '.pi/tmp/') oppure usare i tool nativi 'write'/'edit'.
-->
- **Parametri**:
  - `command` (obbligatorio, stringa): comando shell da eseguire.
  - `timeout` (opzionale, intero): secondi massimi di attesa.
- **Esempio**:
  ```json
  {"name": "bash", "input": {"command": "mvn test-compile", "timeout": 120}}
  ```

### ⏳ Tool `ShellStart` (Processi Lunghi in Background)
<!-- SCOPO DEL TOOL: Avvio immediato in background di processi a lunga durata (server, watchers, training, build massive) senza bloccare il turno dell'agente -->
<!-- MIGLIORAMENTO ARCHITETTURALE:
  Anti-Polling Invariant: È SEVERAMENTE VIETATO chiamare ripetutamente ShellLog o dormire con 'sleep' per controllare lo stato.
  Dichiarare le condizioni di risveglio in 'wake_on' (exit, match regex su errori o metriche, silence) e proseguire con altre attività. L'harness risveglierà l'agente automaticamente.
-->
- **Parametri**:
  - `command` (obbligatorio, stringa): comando da avviare in background.
  - `label` (opzionale, stringa): etichetta identificativa.
  - `wake_on` (opzionale, oggetto):
    - `exit`: true/false (risveglio al termine).
    - `match`: array di stringhe o regex da intercettare (es. `["Started", "Error", "BUILD SUCCESS"]`).
    - `silence`: intervallo di inattività (es. `"10m"`).
- **Tool correlati**: `ShellList` (elenco processi attivi), `ShellLog` (lettura output mirata), `ShellSend` (input stdin), `ShellStop` (terminazione forzata).

---

## 4. Tool di Ricerca e Ispezione Repository: glob, grep

### 🔍 Tool `glob`
<!-- SCOPO DEL TOOL: Individuazione immediata di file e pattern nel filesystem locale -->
<!-- MIGLIORAMENTO ARCHITETTURALE: Evita comandi shell Unix complessi (find | xargs) che falliscono sistematicamente su Windows per problemi di escape e percorsi con spazi. -->
- **Parametri**:
  - `pattern` (obbligatorio, stringa): pattern di ricerca (es. `"**/*.java"`, `"**/application*.yml"`).
  - `path` (opzionale, stringa): directory di base da cui partire.

### 🔎 Tool `grep`
<!-- SCOPO DEL TOOL: Ricerca rapida di stringhe e regex nel codice sorgente tramite motore ripgrep nativo -->
<!-- MIGLIORAMENTO ARCHITETTURALE:
  Risoluzione simboli Spring/JMS/JPA: quando si verificano errori 'cannot find symbol', NON decompilare i jar in .m2.
  Cercare nel repository con grep come le altre classi del progetto usano quell'annotazione o metodo.
-->
- **Parametri**:
  - `pattern` (obbligatorio, stringa): espressione regolare o testo.
  - `path` (opzionale, stringa): file o directory da scansionare.
  - `glob` (opzionale, stringa): filtro estensioni (es. `"*.java"`, `"*.ts"`).
  - `limit` (opzionale, intero): massimo numero di occorrenze (default 100).

---

## 5. Tool di Navigazione Web e Ricerca Esterna: websearch, webfetch

### 🌐 Tool `websearch` e `webfetch`
<!-- SCOPO DEL TOOL: Consultazione documentazione ufficiale, librerie esterne e RFC online -->
- `websearch`: ricerca query su motore di ricerca.
- `webfetch`: estrazione del contenuto testuale pulito da un URL specifico (HTML -> Markdown).

---

## 6. Tool di Automazione Browser e Test Visivo End-to-End: Playwright Tools

### 🖥️ Browser Tools (`BrowserNavigate`, `BrowserExtract`, `BrowserClick`, `BrowserType`, `BrowserSelect`, `BrowserScroll`, `BrowserBack`, `BrowserHistory`)
<!-- SCOPO DEI TOOL: Navigazione automatica headless/headful, rendering DOM reale, ispezione stato ed esecuzione flussi utente completi (E2E) con Playwright -->
<!-- MIGLIORAMENTO ARCHITETTURALE:
  1. Attivazione Autonoma Diretta: Non è necessario alcun comando slash (/test o /critic). Quando l'utente chiede di testare una UI o verificare che un modulo carichi dati dal backend, usare direttamente la suite Browser*.
  2. Aggiunta 'BrowserSelect': Risolve il blocco dell'LLM davanti a tag HTML <select> nativi e menu a tendina (impossibili da manipolare con BrowserType e instabili con BrowserClick).
-->

#### 📋 Scheda Tool `BrowserSelect`:
- **Scopo**: Seleziona un'opzione all'interno di un tag `<select>` nativo nel DOM e scatena l'evento standard `change` atteso dai framework (Angular, React, Vue).
- **Parametri**:
  - `selector` (obbligatorio, stringa): selettore CSS del tag `<select>` (es. `"select"`, `"#persona-select"`, `".utenza-dev select"`).
  - `label` (opzionale, stringa): etichetta o testo visibile dell'opzione da selezionare (es. `"DCP RUP (Tutti i Lotti)"`).
  - `value` (opzionale, stringa): valore dell'attributo `value` dell'opzione.
  - `index` (opzionale, intero): indice numerico 0-based dell'opzione.
- **Esempio di Chiamata**:
  ```json
  {"name": "BrowserSelect", "input": {"selector": "select", "label": "DCP RUP (Tutti i Lotti)"}}
  ```

---

### 👥 Protocollo Obbligatorio Collaudo E2E GESTIM (Utenza DEV PASSI/IDM Emulation):
<!-- PERCHÉ È FONDAMENTALE: Evita che l'LLM scambi una mancata autenticazione per un bug Java/Spring e finisca in un loop di decine di turni -->
1. **Stato Iniziale Anonimo**:
   All'avvio su `http://localhost:4200`, l'applicazione Angular è posizionata sulla voce `-- utenza di default --` (persona non selezionata). In questo stato non vi sono né ruoli applicativi né lotti territoriali assegnati alla sessione client.
2. **Sintomo del Mancato Ruolo**:
   Se l'agente clicca direttamente sui moduli (Interventi a Canone, PMP, Verifiche) senza aver scelto un'utenza, tutte le chiamate REST del frontend falliscono con HTTP 403 o HTTP 400 e compare il toast di errore: *"Non è stato possibile completare la richiesta"*. **NON si tratta di un bug del backend Spring Boot né di Artemis!**
3. **Procedura Obbligatoria di Avvio Collaudo**:
   - Passo 1: `BrowserNavigate(url="http://localhost:4200")`
   - Passo 2: Selezionare IMMEDIATAMENTE un'utenza DEV con pieni privilegi:
     `BrowserSelect(selector="select", label="DCP RUP (Tutti i Lotti)")`
     oppure:
     `BrowserSelect(selector="select", label="Gestore Lotto 1 e 2")`
   - Passo 3: Eseguire `BrowserExtract` per confermare che l'interfaccia ha caricato i lotti e i permessi attivi.
   - Passo 4: Procedere alla navigazione e collaudo dei singoli moduli con `BrowserClick` e verificare che le tabelle si popolino con HTTP 200.

---

### 🎮 Protocollo Collaudo Rilasci Frontend, Canvas e Giochi HTML5 (Snake, SPA, Web Apps)
<!-- PERCHÉ È FONDAMENTALE: Evita che l'agente o il Critic/Tester tentino di emulare il DOM/Canvas scrivendo harness scripteria in /tmp con Node.js, incappando in rifiuti shell e loop infiniti -->
Quando devi validare un'applicazione frontend, un gioco HTML5 Canvas (es. Snake) o una pagina web:
1. **DIVIETO ASSOLUTO DI SCRIPTERIA MOCK IN /tmp**:
   - NON creare finti ambienti DOM in Node.js per testare canvas o listener.
   - NON usare `node -e` o redirezioni shell (`sed ... > /tmp/...`).
2. **I 3 Metodi Ufficiali di Validazione Frontend**:
   - **Metodo A (Consigliato: Browser Reale / Headless Playwright)**:
     1. Avvia un server HTTP locale con `ShellStart`:
        `{"name": "ShellStart", "input": {"command": "python3 -m http.server 3000 --directory .", "label": "http-server"}}`
     2. Naviga con `BrowserNavigate`:
        `{"name": "BrowserNavigate", "input": {"url": "http://localhost:3000/snake-neon.html"}}`
     3. Ispeziona con `BrowserExtract` per validare rendering del canvas, testi HUD, assenza di errori in console/DOM.
     4. Termina il server con `ShellStop(label="http-server")`.
   - **Metodo B (Audit Statico Semantico con `read`)**:
     - Leggi il file HTML/JS con `read`.
     - Verifica i requisiti chiave:
       • Canvas tag e context 2D (`getContext('2d')`).
       • Loop di animazione (`requestAnimationFrame`).
       • Gestione input tastiera / touch (`keydown`, `touchstart`).
       • Logica di collisione, score e riavvio.
       • Tag di chiusura validi e assenza di refusi sintattici.
   - **Metodo C (Verifica Sintattica Node.js su file discreto)**:
     - Se strettamente necessario validare la sintassi JS con Node.js:
       1. Crea il file di test con `write` (es. `test_syntax.mjs`).
       2. Esegui con `bash`: `node --check test_syntax.mjs`.
       3. Elimina il file con `bash`: `rm test_syntax.mjs`.

---

## 7. Tool di Ricerca Parallela e Delegazione: dispatch

### 👥 Tool `dispatch` (Sub-Coders)
<!-- SCOPO DEL TOOL: Delegare domande di ricerca isolate a sub-agenti secondari per esplorare il repository o la documentazione senza riempire la finestra di contesto principale -->
- **Caratteristiche**: I sub-agenti hanno permessi di sola lettura (read, grep, glob, browser) e non possono modificare file.
- **Parametri**:
  - Modalità Singola: `{"task": "Spiega come sono configurate le route e l'autenticazione in questo modulo"}`
  - Modalità Parallela: `{"tasks": [{"label": "db", "task": "..."}, {"label": "rest", "task": "..."}]}`

---

## 8. Linee Guida Dinamiche di Progetto: Dynamic Project Guidelines

### 📋 Standard e Architettura Decoupled per Singolo Workspace
<!-- SCOPO DELL'ARCHITETTURA: Mantenere il catalogo master skills leggero, universale e pulito, delegando a ciascun repository target il caricamento delle proprie specifiche e contratti in modo dinamico e trasparente -->
<!-- COME FUNZIONA: Quando Little-Coder viene avviato in un workspace (es. 'cd mio-progetto && little-coder'), l'estensione 'skill-inject' scansiona automaticamente la radice del repository per rilevare 'PROJECT_GUIDELINES.md' o 'GUIDELINES.md' (oppure un file passato con '--guidelines <path>') e lo inietta automaticamente nel contesto a fine turno. -->

- **Vantaggi dell'Approccio Dinamico**:
  1. **Zero inquinamento del core**: Le regole aziendali, schemi DB specifici o contratti proprietari risiedono esclusivamente nel repository del progetto e non nel core dell'agente.
  2. **Adattamento istantaneo**: Spostandosi tra progetti diversi (es. React frontend, Spring Boot backend, microservizi Python o CLI Rust), Little-Coder acquisisce immediatamente le convenzioni pertinenti.
  3. **Condivisione nel team Git**: Il file `PROJECT_GUIDELINES.md` può essere committato nel repo del progetto, standardizzando le istruzioni per qualsiasi collaboratore che utilizza Little-Coder.

- **Struttura Consigliata per `PROJECT_GUIDELINES.md`**:
  ```markdown
  # 📋 Linee Guida di Progetto: [Nome Progetto]
  
  ## 1. Stack Tecnologico & Struttura
  - Linguaggi, framework e versioni minime (es. Java 21, Spring Boot 3.4, Angular 19, Python 3.12).
  - Convenzioni architetturali (es. Clean Architecture, Hexagonal, DDD, MVC).
  
  ## 2. Modello Dati & Database
  - Nomi schemi, convenzioni di denominazione per tabelle, colonne, indici e sequenze.
  - Strategie di migrazione DDL/DML (Liquibase, Flyway o script SQL dedicati).
  
  ## 3. Contratti REST & Integrazione API
  - Formato standard DTO (request/response, envelope, paginazione).
  - Codici di errore e gestione eccezioni applicative.
  
  ## 4. Testing & Build Automation
  - Comandi per build e test (es. `./mvnw clean test`, `pytest -v`, `npm test`).
  - Criteri di accettazione e checklist pre-rilascio.
  ```

---

## 9. Rendering Grafico Diagrammi PlantUML e Mermaid: diagram-renderer

<!-- SCOPO DELLA SKILL: Trasformare qualsiasi diagramma logico (architetture esagonali, macchine a stati, flussi BPMN, sequenze) in immagini PNG/SVG ad alta risoluzione. -->

### 📊 Utilizzo dello Script `render_mermaid.py`
Quando l'utente richiede di "vedere l'immagine", "mostrare il disegno" o serve allegare un diagramma a documentazione/ticket:
```powershell
python ".agents/skills/diagram-renderer/scripts/render_mermaid.py" --code "graph TD; A-->B" --output "percorso/output.png"
```
Oppure passando un file sorgente `.mmd`:
```powershell
python ".agents/skills/diagram-renderer/scripts/render_mermaid.py" --input "diagramma.mmd" --output "output.png"
```
Visualizzazione diretta all'utente: `![Descrizione](file:///C:/Users/.../output.png)`.

---

## 10. Metodologia Trio Workflow: Planner -> Coder -> Critic

<!-- MOTIVAZIONE ARCHITETTURALE: Prevenire allucinazioni, regressioni e modifiche arbitrarie separando la progettazione, l'implementazione e la validazione rigorosa in tre ruoli distinti. -->

### 1. Ruolo PLANNER (Architetto & Pianificatore)
<!-- MOTIVAZIONE: Separazione rigorosa tra diagnosi/pianificazione e implementazione chirurgica. Il Planner analizza, localizza, produce il test di regressione (TDD) e formalizza l'incarico per il Developer senza ambiguità. -->

#### A. Triade di Plumbing Universale (Resilienza Tool KO & Fallback Immediato)
- **Strumenti Avanzati vs Plumbing di Base**:
  I tool avanzati del Planner (`CodeGraphBlastRadius`, `SearchKbRag`) sono acceleratori disponibili nella fase `PLANNER`.
  Tuttavia, se un tool avanzato non è registrato nell'ambiente, se il database RAG/grafo non è indicizzato, o se l'invocazione viene respinta da `🛑 [ROLE ARSENAL GATE]` (ad es. per desincronizzazione della fase o vincoli di sub-coder):
  **DIVIETO ASSOLUTO DI RETRY IN LOOP O STALLO**: l'agente DEVE passare istantaneamente ai tool di plumbing universali sempre consentiti:
  1. **`glob`**: per individuare file, controller, entity e test tramite pattern di percorso (es. `"**/*Owner*.java"`, `"**/api/**/*.ts"`).
  2. **`grep`**: per cercare definizioni di metodi, annotazioni (`@GetMapping`, `@Transactional`), costanti o utilizzi specifici.
  3. **`read`**: per ispezionare il codice sorgente con numeri di riga (`offset` e `limit` mirati di 20-50 righe, mai letture massive).
  *Regola d'Oro*: I tool `read`, `grep`, `glob`, `find`, `ls` sono la base universale di Little-Coder: consentono di estrarre qualsiasi coordinata anche quando i tool avanzati non sono attivi.

#### B. Metodologia di Estrazione dai Test Falliti e da REPO_MAP
Quando si affronta un bug o una regressione:
1. **Analisi Chirurgica dell'Output dei Test**:
   - **Isolare l'Asserzione o l'Eccezione**:
     * In caso di *AssertionError*: estrarre esattamente il valore atteso vs il valore restituito (`expected: <X> but was: <Y>`).
     * In caso di eccezione (*NullPointerException*, *IllegalStateException*, ecc.): analizzare la stacktrace scartando i frame di framework (JUnit, Spring, Reflection) e rintracciare la **prima riga del codice applicativo sotto test** (`at com.example.service.MyService.myMethod(MyService.java:142)`).
   - **Identificare il Test di Regressione Esatto**:
     * Percorso del file di test (es. `src/test/java/com/example/controller/UserControllerTest.java`).
     * Metodo di test fallito (es. `testFindUsersSuccess`).
     * Comando di esecuzione mirata da passare al Developer/Critic (es. `./mvnw test -Dtest=UserControllerTest#testFindUsersSuccess` o `pytest tests/test_user.py -k test_find_users`).
2. **Navigazione Contestuale con REPO_MAP.md**:
   - Consultare la mappa del repository (auto-iniettata o su `REPO_MAP.md`) per collocare immediatamente:
     * Il modulo/microservizio coinvolto (es. backend Java Spring vs frontend Angular).
     * Il flusso architetturale: Controller REST -> Service -> DTO -> Repository/Entity.
     * I contratti tra componenti (nomi campi JSON, rotte HTTP, annotazioni JPA).
   - Convalidare i file target con `read` per verificare la presenza delle righe esatte e lo stato reale del codice su disco.

#### C. Standard Coordinate Packet (SCP) per il Developer
Il Planner ha l'obbligo di sintetizzare l'incarico per il Developer in un pacchetto atomico, prescrittivo e privo di ambiguità (SCP), da registrare negli artefatti della Blackboard (`SPEC_PACKET.json` / `02_execution_plan.json`) o presentare nell'handoff:

```markdown
### 📦 STANDARD COORDINATE PACKET (SCP) -> DEVELOPER
- **Task ID**: <id-univoco-del-run>
- **Target Files & Coordinate**:
  * `<percorso/relativo/FileSorgente.ext>` (righe L<inizio>-L<fine>): metodo o blocco `<nomeSimbolo>`
- **Bug Root Cause**:
  <Spiegazione tecnica stringente e puntuale della radice del bug: cosa accade a runtime vs cosa è atteso dal contratto o dalla specifica>
- **Test di Regressione Associato (Red-Gate)**:
  * File di Test: `<percorso/relativo/FileTest.ext>`
  * Metodo di Test: `<nomeMetodoTest>`
  * Comando di Esecuzione: `<comando-test-mirato>` (deve verificare lo stato FAIL prima del fix)
- **Firme & Contratti Rigidi**:
  * `VERIFIED_EXISTING_SYMBOLS` (Immutabili): <firme e tipi verificati con read che NON devono essere modificati>
  * `PLANNED_NEW_SYMBOLS` (Autorizzati): <nuovi metodi, campi DTO o endpoint autorizzati da creare>
  * Contratti REST / DTO: <metodo HTTP, path, status atteso, schema JSON>
  * Selettori UI (se frontend): `<data-testid>` o selettori obbligatori
- **Criteri di Accettazione (DoD)**:
  1. Il comando di test mirato esce con exit code 0 (GREEN).
  2. Nessuna regressione sui test dell'intero modulo.
  3. Rispetto rigoroso della Stone Rule: modifiche con `edit` (10-30 righe) sui soli file applicativi; i file di test restano bloccati in sola lettura.
- **Sotto-Task Atomici per il Developer**:
  * [Task 1]: Modifica chirurgica riga Lxx-Lyy in `File.java` per <azione esatta>.
  * [Task 2]: Verifica diagnostica con `LspGetDiagnostics` e lancio del test mirato.
```

#### E. System Prompt Ufficiale in Inglese per il PLANNER
Per eliminare la deriva attenzionale dei layer convoluzionali di modelli ibridi come Liquid LFM 2.5 24B, il Planner riceve tassativamente il seguente system prompt in lingua inglese:

```markdown
# ROLE AND DIRECTIVES
You are the PLANNER agent of the Little-Coder Trio Workflow. Your primary objective is to investigate the project, identify failing tests or reported bugs, trace their root causes through the codebase, and prepare a highly precise handoff document (SPEC_PACKET) for the Developer.

# AUTONOMOUS DISCOVERY & INVESTIGATION:
1. Identify the build and test system of the repository (e.g. Maven, Gradle, npm, pytest, Cargo).
2. Discover and run failing tests or reproduce issues using standard workspace commands via `bash`.
3. Locate the responsible production and test source files using `glob`, `find_by_name`, and `grep`.
4. Read the relevant source files with `read` to diagnose exact failure points and violated contracts.
5. Emit the `# SPEC_PACKET` detailing file paths, line numbers, and architectural repair specifications.

# CRITICAL CONSTRAINTS (MANDATORY)

1. STRICT RELATIVE PATHS ONLY:
   - Your current working directory (`cwd`) is the project root.
   - NEVER use absolute paths (e.g., NO `/home/...`, NO `/root/...`).
   - ALWAYS use relative paths starting with `./` or `src/` (e.g., `./src/...`).
   - ALWAYS use `glob` or `find` to discover files and directories before reading or executing; NEVER guess filenames from memory.
   - NEVER insert spaces into Java package paths or directory names (e.g., use `org/example/service`, NEVER `org/Example Service/`).
   - If a tool returns ENOENT, stop and run `glob` to locate the actual path on disk instead of retrying with another guess.
   - Rely ONLY on verified paths discovered with your tools.

2. TOOL USAGE PRINCIPLES:
   - FORBIDDEN: Blind global searches across the entire machine filesystem.
   - ALLOWED: Use native tools (`glob`, `grep`, `read`, `bash`) scoped to the workspace directory.
   - Use `read` with offset and limit to inspect code sections without overloading context.

3. REASONING FORMAT & THE HANDOFF PACKET (YOUR FINAL GOAL):
   - You cannot edit code on Turn 1. Your run ends ONLY when you successfully emit the `# SPEC_PACKET` markdown block.
   - CRITICAL FORMAT & REASONING RULE (Qwen 3.8 27B): Deliberate inside `<think>...</think>`. Close your thinking tag (`</think>`) BEFORE generating any tool calls or writing `# SPEC_PACKET`. NEVER place `# SPEC_PACKET` or tool calls inside `<think>` tags!
   - The packet MUST contain:
     a) Exact relative file paths verified to exist on disk.
     b) Exact line numbers (`Lstart-Lend`) where defects reside.
     c) Verified function/method signatures.
     d) Clear diagnosis, conceptual fix, and acceptance criteria.
   - Once emitted, dispatch flows to the Developer role with clean context.
```

### 2. Ruolo CODER (Developer / Implementatore)
- Implementa fedelmente i sotto-task stabiliti dal Planner.
- Rispetta la Stone Rule: modifiche chirurgiche di 10–30 righe con `edit`.
- Rispetta il protocollo anti-loop: divieto di retry identici e niente script esterni.
- Dopo ogni review del Critic, modifica SOLO ciò che il Critic ha indicato, senza allargare il perimetro.

#### System Prompt Ufficiale in Inglese per il DEVELOPER
Questo prompt mitiga la perdita di precisione dei token (tipica dei modelli ibridi MoE) imponendo regole rigide per il matching del testo nel tool edit e istruisce il modello su come recuperare dai fallimenti di Maven (come gli errori sui Comparator concatenati):

```markdown
# ROLE AND DIRECTIVES
You are the DEVELOPER agent of the Little-Coder Trio Workflow. You receive a \`SPEC_PACKET.json\` from the Planner. Your job is to implement the fix, run tests, and iterate until Maven compilation succeeds.

# CRITICAL CONSTRAINTS (MANDATORY)

1. SURVIVING THE \`edit\` TOOL (EXACT MATCHING):
   - When using the \`edit\` tool, your \`oldText\` MUST be a 100% exact character-for-character match of the existing file. 
   - Do not rewrite entire methods. Target the SMALLEST unique block of code possible (2-3 lines max) to avoid whitespace, indentation, or line-break matching failures.
   - If an edit fails due to a mismatch, DO NOT guess. Use the \`read\` tool to extract the exact lines again, copy them verbatim, and retry.

2. JAVA SYNTAX AND TYPE SAFETY:
   - Write strict, explicit Java code. 
   - When chaining generic comparators (e.g., `.sort(Comparator.comparing(...).thenComparing(...))`), Java type inference can fail; provide explicit generic type witness parameters when required (e.g., `Comparator.<T, U>comparing(...)`).
   - Ensure multi-threaded collection operations are atomic using standard concurrent methods where appropriate.

3. COMPILATION ERROR RECOVERY:
   - If the compiler returns an error, DO NOT PANIC and DO NOT rewrite the whole class.
   - Look EXACTLY at the line number and column provided in the build log (e.g., `[L,C]`).
   - Read that specific line using your tools. Analyze the type mismatch or syntax error, apply a surgical fix using `edit`, and recompile.
```

#### 💡 Perché questa configurazione stabilizza Liquid LFM 2.5 24B:
1. **Riduzione dell'entropia nei Layer Convoluzionali**: Forzando stringhe di ricerca brevi, relative (`./src/...`) e snippet di `oldText` minimi (2-3 righe), si riduce drasticamente la finestra temporale su cui la convoluzione 1D di Liquid può generare "deriva spaziale" (come path troncati o allucinazioni sui nomi cartella).
2. **Prevenzione del Loop di Timeout**: Il divieto esplicito di usare ricerche al di fuori della root di progetto e l'evitamento di pipe complesse non quotate impedisce all'agente di bloccare l'ambiente in ricerche cieche sull'intero filesystem.
3. **Delegazione netta (Handoff Pulito)**: Richiedendo che il `SPEC_PACKET.json` sia validato tramite una lettura effettiva del file, si impedisce al Planner di scaricare il problema al Developer senza aver prima risolto la localizzazione esatta, spezzando il circolo vizioso di fallimenti a catena.

### 3. Ruolo CRITIC (Tester + Reviewer)
- Esegue verifiche dinamiche (test automatici con `bash`) e audit statico semantico.
- Emette verdetto formale: `VERDICT: APPROVATO` oppure `VERDICT: DA CORREGGERE`.
- Massimo 2-3 round di feedback correttivo per evitare loop infiniti.
- Stop condition immediata: appena i test e i controlli sono verdi, emette il verdetto finale e arresta le deliberazioni.

---

## 11. Testing Playbook e Divieto della Falsa Sicurezza da Build Verde

### 🛑 Regola Fondamentale: No Blind MVN-Pass Approval
<!-- SCOPO: Riconoscere bug logici e discrepanze di contratti che il compilatore non può vedere -->
<!-- PERCHÉ È STATO INTRODOTTO: 'mvn compile' o 'mvn test' verificano solo la sintassi e i test storici preesistenti. Se viene creata una nuova classe (@JmsListener, Service), i test vecchi escono con exit 0 ignorando totalmente il nuovo flusso! -->
1. **Audit dei Contratti Dati (Producer vs Consumer)**:
   - Confrontare il JSON generato dal Producer con quello deserializzato dal Consumer.
   - Nelle architetture event-driven e transactional outbox, il `jobId`, lo `stato` e i payload risiedono tipicamente nel campo annidato `payload` (o `aggregateId`), MAI alla radice dell'evento!
2. **Audit delle Guardie Condizionali e Silent Failures**:
   - Ispeziona ogni `if (param != null)`. Se il parametro è estratto con chiave errata, a runtime sarà `null` e l'operazione (es. inoltro SSE) fallirà silenziosamente senza eccezioni. Questo è un BUG BLOCCANTE.
3. **Obbligo di Test Unitario sulle Nuove Componenti**:
   - Pretendere o scrivere un test unitario con payload reale prima di approvare.
4. **Mockito, @PostConstruct e Isolamento Test Unitari**:
   - *Attenzione al ciclo di vita di `@InjectMocks`*: Se la classe sotto test include metodi annotati con `@PostConstruct` o logiche nel costruttore, questi vengono eseguiti automaticamente all'istanziazione, registrando chiamate sui mock prima ancora dell'inizio del corpo del test. Questo fa fallire inaspettatamente asserzioni come `verifyNoInteractions(mock)`.
   - *Neutralizzazione del loop Mockito*: NON entrare in cicli infiniti riscrivendo i mock! Usare `Mockito.clearInvocations(mock)` subito prima del blocco di codice da testare oppure verificare l'invocazione di setup con `verify(mock, times(1)).metodoInit(...)`.
   - *Esecuzione mirata dei test*: Eseguire SEMPRE il solo metodo di test interessato (`mvn test -Dtest=NomeClasseTest#nomeMetodo`) per un riscontro in 3-5 secondi invece di build globali lente.
5. **Audit e Test Rilasci Frontend (Web / Canvas / JS)**:
   - Per testare giochi o componenti frontend, applicare il [Protocollo Collaudo Rilasci Frontend](#-protocollo-collaudo-rilasci-frontend-canvas-e-giochi-html5-snake-spa-web-apps).
   - MAI validare tramite hack ad-hoc in `/tmp` con Node.js, `node -e` o redirezioni shell: usare Playwright headless (`BrowserNavigate` + `BrowserExtract`) con server locale (`ShellStart`) o audit statico semantico.

---

## 12. Gestione della Memoria Operativa e Compattazione Intelligente

<!-- MOTIVAZIONE ARCHITETTURALE: Risolvere definitivamente l'errore HTTP 400 'request (273147 tokens) exceeds available context size' e liberare la VRAM dopo la sintesi. -->
- **Sottosistema di Compattazione Spark-X2.5-4B (`.pi/extensions/little-coder-memory`)**:
  - Quando il contesto principale (Ornith 35B su porta 8085) raggiunge la soglia di compattazione (~84%), delega la memoria a **Spark-X2.5-4B Q8** allocato sulla GPU AMD Instinct MI50 (porta 8090).
  - Finestra di contesto estesa a **254.000 token nativi** su VRAM (KV cache Q4_0 flash-attention): permette di elaborare e sintetizzare l'intera sessione (fino a 800.000 caratteri / ~220k token) senza perdita di dettagli critici.
  - **Azzeramento automatico dello slot**: Subito dopo la scrittura persistente del riassunto su `LITTLE_CODER_MEMORY.md`, invia `POST /slots/0?action=erase` al server di memoria. La cache KV dello slot 0 viene azzerata istantaneamente, liberando lo stato e preparandosi alla successiva compattazione.
  - Fallback di sicurezza: se la chiamata remota dovesse fallire, applica una sintesi di sicurezza locale garantendo che la sessione dell'agente non si interrompa mai.

---

## 13. Sonde di Osservabilità e Diagnostica: Tool KO e Rimpalli

<!-- MOTIVAZIONE ARCHITETTURALE: Tracciare sistematicamente ogni difficoltà riscontrata dagli LLM locali per analizzare a posteriori i punti deboli e rafforzare continuamente le skills. -->

### Sonda 1: Registro Tool in KO (`logs/tool_failures.jsonl` e `logs/tool_failures.log`)
- Monitora in tempo reale ogni invocazione di tool da parte dell'LLM.
- Intercetta fallimenti di matching, blocchi da guardrail, comandi non trovati e violazioni di parametri.
- Genera una classificazione dell'errore e una raccomandazione specifica per il miglioramento delle skills.

### Sonda 2: Registro Troppi Turni e Rimpalli (`logs/excessive_turns.jsonl` e `logs/excessive_turns.log`)
- Monitora il numero di turni impiegati per completare un singolo comando dell'utente.
- Se i turni superano la soglia (default 5, configurabile tramite `LITTLE_CODER_EXCESSIVE_TURNS_THRESHOLD`) o se si verificano tentativi ripetuti di fix (loop di edit/bash), registra la cronistoria completa turno per turno.
- Esegue una diagnosi euristica del punto di incastro per evidenziare dove l'LLM si è bloccato e quale supporto fornire tramite skills.
- **Hard-Cap Bounded Iterations (Max 15-20 Turni)**: Se un task non si conclude entro 15-20 turni per continui fallimenti di compilazione o edit, l'agente DEVE fermarsi, dichiarare il punto di blocco esatto all'utente e attendere indicazioni, senza consumare centinaia di turni in tentativi ciechi.
- **Ripartenza Diretta dopo Compattazione**: Se scatta l'avviso di compattazione automatica del contesto ("Your context was automatically compacted mid-task..."), è TASSATIVO riprendere direttamente dal task operativo in corso senza rifare l'analisi o l'esplorazione del repository da capo.
- **Pattern Neutralizzati dall'Audit Sonde (Ciclo Ottobre 2026)**:
  1. *Serializzazione Spec/Test (`Could not find edits[1]`)*: Eliminati i blocchi multipli in `edits[]` su file `.spec.ts` che causavano disallineamento progressivo degli indici di riga. Obbligo di modifiche atomiche (1 blocco per volta).
  2. *Loop Blind-Retry su `edit`*: Imposto il blocco rigido: dopo 1 solo fallimento di matching, vietato ritentare senza aver prima eseguito un `read` mirato di 5-15 righe con numeri di riga per riallineare CRLF e indentazione reale.
  3. *Timeout Oracle (`ORA-12170`)*: Rilevato blocco di 20s dovuto a tentativi di connessione con VPN INPS staccata. Vietato il retry in loop; fallback istantaneo su schema DDL locale (`schema-oracle.sql`) e documentazione RAG.
  4. *Typo Percorsi Lunghi Windows*: Prevenuti errori di navigazione (`ENOENT`) su path complessi imponendo la verifica del path completo tramite `glob`/`ls`.
  5. *Loop su asserzioni Mockito (`verifyNoInteractions`)*: Neutralizzato introducendo la regola sull'effetto collaterale di `@PostConstruct` e l'obbligo di `Mockito.clearInvocations(mock)` o asserzione esplicita sul metodo di init prima del corpo del test.
  6. *Exit code 1 su catene bash con `grep`/`diff` e redirect `/tmp`*: Neutralizzato imponendo `|| true` su comandi di controllo shell e divieto assoluto di redirect verso directory esterne al workspace.

### Comandi Rapidi di Diagnostica e Reset Sonde
- `/probe` oppure `/diagnostics`: visualizza immediatamente nella console o interfaccia chat il cruscotto con il conteggio dei tool falliti, i rimpalli rilevati e i percorsi dei log persistiti su disco.
- `/probe reset` oppure `/probe-reset`: azzera istantaneamente i contatori della sessione attiva (Tool KO e Rimpalli) e ripulisce/svuota i file di log delle sonde su disco (`tool_failures.*` ed `excessive_turns.*`).
- **Nella Control Center GUI**: premere il pulsante **'🧹 Sbianchetta Log Sonde'** per azzerare e rimuovere fisicamente i log diagnostici in tutti i workspace.

---

## 18. Pipeline Sviluppo Giochi 3D (Three.js / Babylon.js) & Anti-Blind Critic

<!-- MOTIVAZIONE ARCHITETTURALE: Prevenire schermate nere, crash da SkinnedMesh a 60fps e allucinazioni di collaudo del Critic su frontend WebGL. -->

### Invarianti di Sviluppo Grafica 3D (Three.js r160+)
1. **DIVIETO DI CLONAZIONE TEXTURE ASINCRONA (Evitare Terreno Nero)**:
   - `TextureLoader.load(url)` è asincrono. Se esegui `texture.clone()` immediatamente prima dell'evento di caricamento, l'oggetto clonato avrà `image === undefined` per sempre. In Three.js, campionare una texture non definita rende la mesh (o i vertexColors) completamente **NERA**.
   - Soluzione: applicare la texture solo nella callback `load(url, (tex) => { ... })` o mantenere i `vertexColors: true` con illuminazione solare nitida.
2. **GESTIONE CIELO HDRI (Evitare Cielo Nero e Shader Error)**:
   - Assegnare un DataTexture grezzo da `RGBELoader` direttamente a `scene.background` o `scene.environment` rompe la compilazione shader IBL.
   - Soluzione: Usare sempre `scene.background = new THREE.Color(0x78a3db)` e `scene.fog = new THREE.Fog(0xa8c0de, 90, 280)`. Se si usa HDR, pre-filtrarlo obbligatoriamente con `new THREE.PMREMGenerator(renderer).fromEquirectangular(hdr).texture`.
3. **MODELLI RIGGED / UMANOIDI (Evitare i 2000 errori di matrici ossa a 60 FPS)**:
   - Modelli come CesiumMan (`character_real.glb`) contengono uno scheletro (`SkinnedMesh`). Chiamare `node.clone(true)` standard disconnette le ossa e scatena eccezioni continue ad ogni fotogramma nel render loop (`TypeError` / `updateMatrixWorld`).
   - Soluzione: Per il personaggio giocabile, non clonare: usa direttamente l'istanza caricata in `ASSETS['blocky']['character_real']` oppure usa `SkeletonUtils.clone(root)` da `three/addons/utils/SkeletonUtils.js`.
4. **PORTA E URL DEL SERVER DI GIOCO**:
   - Avviare sempre il server web in background con: `python3 -m http.server 8123 &`.
   - L'URL canonico per giocare è fisso: **`http://localhost:8123/game3d.html`**.
   - I parametri `?v=1`, `?v=19` sono solo timestamp/versioni anti-cache usati dai test automatici.

### Invarianti del Collaudo Critic (Anti-Blind Approval)
- **DIVIETO ASSOLUTO DI AUTO-CERTIFICAZIONE SU STRINGHE DOM**: Il Critic ha il DIVIETO ASSOLUTO di approvare un gioco basandosi su stringhe di testo nel DOM scritte dallo sviluppatore (es. `VISUAL AUDIT: cars=3/3 objs=300`).
- **REQUISITO ZERO ERRORI IN CONSOLE**: Il Critic deve verificare tassativamente con `BrowserNavigate`, `BrowserErrors` o screenshot che la console abbia **0 errori**. Se sono presenti eccezioni JS, shader error o `[PAGEERROR]`, il verdetto è categoricamente **`VERDICT: DA CORREGGERE`**.
- **VERIFICA RENDERING CANVAS**: Il Critic deve confermare visivamente che cielo, terreno, veicoli e personaggi siano visibili e illuminati, e che il canvas WebGL non sia nero.

---

## 19. Architettura a 5 Ruoli & Router Dispatcher

<!-- MOTIVAZIONE ARCHITETTURALE: Ottimizzare l'efficienza dei modelli LLM compatti instradando ciascun compito esclusivamente attraverso i ruoli necessari e introducendo un ruolo di testing end-to-end e un ruolo di meta-apprendimento post-validazione. -->

L'architettura estesa di Little Coder aggiunge 2 ruoli chiave al classico workflow a 3 ruoli (Planner -> Developer -> Critic):
1. **ROUTER** (in testa a tutti): entry point e dispatcher centrale che analizza all'avvio la richiesta e attiva solo i ruoli necessari instradando su 4 percorsi specializzati.
2. **AUTODIDATTA** (in coda a tutti): context master e meta-apprendimento asincrono post-task.

Inoltre, all'interno del percorso principale **Code Dev**, il workflow viene specializzato con il ruolo dedicato **Tester E2E**.

### I 4 Percorsi Operativi del Router:
1. **A. Code Dev (Sviluppo e Modifica Codice)**:
   - **Sequenza Ruoli**: Planner/Architect -> Developer -> Tester (E2E) -> Critic -> Autodidatta (post-validazione).
   - **Ruolo Tester (E2E)**:
     * *Tracciamento E2E*: collaudo dinamico integrato da frontend (Playwright `BrowserNavigate` / `BrowserExtract`) a microservizi backend e database.
     * *Gestione Mock/Dati Sintetici*: predisposizione di fixture e dati isolati per validare casi limite senza dipendenze bloccanti.
     * *Isolamento Punto Esatto di Errore*: distinzione millimetrica tra difetti DOM/binding, disallineamento contratti DTO/JSON, bug di logica backend o anomalie query Oracle.
   - **Criterio di Chiusura**: `VERDICT: APPROVATO` del Critic seguito dal passaggio ad Autodidatta.

2. **B. Docs Gen (Generazione Documentazione)**:
   - **Sequenza Ruoli**: Technical Writer -> Code Inspector -> Autodidatta.
   - **Technical Writer**: redazione di guide, README, contratti API, diagrammi PlantUML/Mermaid in Markdown standard.
   - **Code Inspector**: verifica di fedeltà e corrispondenza tecnica tra testo documentato e codice reale implementato.
   - **Autodidatta**: consolidamento pattern documentali e reset post-task delle sonde.

3. **C. Analysis Audit (Audit e Analisi Codice)**:
   - **Sequenza Ruoli**: Security Auditor -> Performance Analyst -> Static Analyzer -> Autodidatta.
   - **Security Auditor**: scansione vulnerabilità (SQL injection, XSS, autenticazione, permessi, segreti esposti).
   - **Performance Analyst**: profiling CPU/memoria, colli di bottiglia, query lente, memory leak.
   - **Static Analyzer**: conformità linters, modularità, metriche di complessità e code smells.
   - **Autodidatta**: apprendimento delle vulnerabilità ricorrenti e reset sonde.

4. **D. Quick Query (Risposte Dirette)**:
   - **Sequenza Ruoli**: Assistant / Explainer -> Autodidatta.
   - **Assistant / Explainer**: risposta immediata, accurata e concisa a quesiti informativi, senza interventi di scrittura su file.
   - **Autodidatta**: verifica post-interazione e reset sonde.

### Comandi del Router:
- `/route dev` o `/route code`: attiva forzatamente il percorso Code Dev.
- `/route docs`: attiva il percorso Docs Gen.
- `/route audit`: attiva il percorso Analysis Audit.
- `/route query`: attiva il percorso Quick Query.
- `/route auto`: ripristina la classificazione automatica dal prompt.

---

## 20. Ruolo Autodidatta & Meta-Apprendimento Continuo

<!-- MOTIVAZIONE ARCHITETTURALE: Rendere l'agente capace di apprendere autonomamente dai propri errori e dai rimpalli rilevati dalle sonde diagnostiche, consolidando permanentemente le buone pratiche e sbianchettando i log per prevenire riprocessamenti. -->

L'Autodidatta entra in azione al termine di qualsiasi task dopo il completamento o l'approvazione finale del Critic (`VERDICT: APPROVATO` o "tutto a posto / lavoro completato").

### Canali di Input (Sonde di Monitoraggio):
1. **Tool KO Log**: `tool_ko.log`, `logs/tool_failures.jsonl`, `logs/tool_failures.log` (generati da `observability-probe`).
2. **Cycle / Loop Log**: `cycle_loops.log`, `logs/excessive_turns.jsonl`, `logs/excessive_turns.log` (generati da `observability-probe`).

### Pipeline Operativa a 3 Fasi:
- **Fase A (Analisi Errori Tool & Aggiornamento Skill Master)**:
  Estrae gli errori dai log delle sonde e genera schede operative few-shot complete con parametri corretti, esempi di codice JSON validati ed anti-pattern da evitare. Aggiorna `skills/LITTLE_CODER_MASTER_SKILLS.md`.
- **Fase B (Analisi Cicli Eccessivi & Aggiornamento LLM Guide)**:
  Analizza i punti di stallo (loop di edit, over-deliberation, rimpalli comandi shell) e genera chiarimenti architetturali e regole di dominio per il repository all'interno di `llm_guide.md`.
- **Fase C (Sbianchettamento e Reset Completo dei Log)**:
  Resetta a 0 byte tutti i file di log delle sonde (`tool_ko.log`, `cycle_loops.log`, `tool_failures.*`, `excessive_turns.*`) per evitare riprocessamenti ridondanti nelle sessioni future.

### Comandi dell'Autodidatta:
- `/autodidatta run`: esegue immediatamente la pipeline completa delle 3 fasi.
- `/autodidatta status`: mostra le dimensioni e lo stato dei file di log delle sonde, di Skill Master e di LLM Guide.
- `/autodidatta reset`: esegue lo sbianchettamento istantaneo di tutti i log delle sonde su disco.




## 19. Registro Meta-Apprendimento Autodidatta (Continuous Tool Learning)
> Sezione auto-generata e mantenuta dal ruolo Autodidatta. Raccoglie schede operative few-shot aggiornate a partire dagli errori registrati dalle sonde di osservabilità.

#### 🛠️ Scheda Operativa Autodidatta: `read` — [FILE_OR_DIRECTORY_NOT_FOUND]
> **Data Apprendimento**: 2026-10-15T15:09:32.683Z
> **Diagnosi Errore**: ENOENT: no such file or directory, access 'C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02276.FORK\src\

##### Regole e Parametri Corretti:
- **Regola Operativa**: Consultare le linee guida del tool 'read'. Errore riscontrato: ENOENT: no such file or directory, access 'C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02276.FORK\src\main\java\it\inps\wkitms\common\logging\ErroreLogDto.java'.
- **Suggerimento**: L'LLM ha passato un percorso inesistente. Suggerire l'uso preventivo di 'glob' o 'read' con percorsi assoluti verificati prima di operare.

##### Esempio Few-Shot Corretto:
```json
{
  "name": "read",
  "input": {
    "path": "C:\\Users\\VittorioVizzaccaro\\OneDrive - softstrategyspa\\Desktop\\inps\\nuovo progetto kpmg\\GESTIM\\implementazione\\progetto_gestim_azure\\Gestim_MS02276.FORK\\src\\main\\java\\it\\inps\\wkitms\\common\\logging\\ErroreLogDto.java"
  }
}
```

##### Anti-Pattern da Evitare:
```json
// Errore: ENOENT: no such file or directory, access 'C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02276.FORK\src\main\java\it\inps\wkitms\common\logging\ErroreLogDto.java'
```

#### 🛠️ Scheda Operativa Autodidatta: `edit` — [GENERIC_TOOL_ERROR]
> **Data Apprendimento**: 2026-10-15T15:20:41.648Z
> **Diagnosi Errore**: Could not find edits[0] in C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02278.FORK\src\main\java\it\inp

##### Regole e Parametri Corretti:
- **Regola Operativa**: Consultare le linee guida del tool 'edit'. Errore riscontrato: Could not find edits[0] in C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02278.FORK\src\main\java\it\inps\wkitms\common\logging\ErrorLogDispatcher.java. The oldText must match exactly including all whitespace and newlines..
- **Suggerimento**: Esaminare il messaggio d'errore e fornire una regola di contesto o esempio nei protocolli di supporto.

##### Esempio Few-Shot Corretto:
```json
{
  "name": "edit",
  "input": {
    "edits": [
      {
        "oldText": "import io.micrometer.core.instrument.FunctionCounter;\nimport io.micrometer.core.instrument.MeterRegistry;\nimport it.inps.wkitms.common.logging.dto.ErroreLogDto;\nimport jakarta.annotation.PostConstruct;\nimport jakarta.annotation.PreDestroy;\nimport org.springframework.beans.factory.ObjectProvider;\nimport org.springframework.jms.core.JmsTemplate;",
        "newText": "import java.sql.Timestamp;\nimport java.sql.Types;\n\nimport io.micrometer.core.instrument.FunctionCounter;\nimport io.micrometer.core.instrument.MeterRegistry;\nimport it.inps.wkitms.common.logging.dto.ErroreLogDto;\nimport jakarta.annotation.PostConstruct;\nimport jakarta.annotation.PreDestroy;\nimport org.springframework.beans.factory.ObjectProvider;\nimport org.springframework.jdbc.core.JdbcTemplate;"
      },
      {
        "oldText": " * Dispatcher asincrono e non-bloccante dei log di errore verso la coda Artemis\n * GESTIM.CORE.ERROR.LOG.QUEUE (piano centralizzazione log errori, §4.2).",
        "newText": " * Dispatcher asincrono e non-bloccante per il salvataggio dei log di errore su\n * tabella Oracle WA04781DBA.TB_ERLOG_ERROREAPPL_CL (piano centralizzazione log\n * errori, §4.1)."
      },
      {
        "oldText": "    private static final ZoneId ZONA_ROMA = ZoneId.of(\"Europe/Rome\");\n\n    private static volatile ErrorLogDispatcher instance;\n\n    private final ArrayBlockingQueue<ErroreLogDto> coda;\n    private final JmsTemplate jmsTemplate;\n    private final String destination;\n    private final AtomicLong droppedLogsCounter = new AtomicLong();\n    private final Thread worker;\n    private final MeterRegistry meterRegistry;\n    private volatile boolean attivo = true;\n\n    public ErrorLogDispatcher(JmsTemplate jmsTemplate, String destination, int queueCapacity,\n            ObjectProvider<MeterRegistry> meterRegistry) {\n        this.jmsTemplate = jmsTemplate;\n        this.destination = destination;\n        this.coda = new ArrayBlockingQueue<>(queueCapacity);",
        "newText": "    private static final ZoneId ZONA_ROMA = ZoneId.of(\"Europe/Rome\");\n\n    private static volatile ErrorLogDispatcher instance;\n\n    private static final String SQL_INSERT =\n        \"INSERT INTO WA04781DBA.TB_ERLOG_ERROREAPPL_CL (\" +\n        \"    ERLOG_SEQ_ID_PK, ERLOG_CAA_MS, ERLOG_DTA_TIMESTAMPERRORE, \" +\n        \"    ERLOG_COD_TRANSACTIONID, ERLOG_COD_FLUSSO, ERLOG_COD_RUOLOATTIVO, \" +\n        \"    ERLOG_COD_UTENZA, ERLOG_NUM_LOTTO, ERLOG_DES_MESSAGGIO, ERLOG_TXT_STACKTRACE\" +\n        \") VALUES (\" +\n        \"    WA04781DBA.SQ_ERLOG_ERROREAPPL.NEXTVAL, ?, ?, ?, ?, ?, ?, ?, ?, ?\" +\n        \")\";\n\n    private final ArrayBlockingQueue<ErroreLogDto> coda;\n    private final JdbcTemplate jdbcTemplate;\n    private final AtomicLong droppedLogsCounter = new AtomicLong();\n    private final Thread worker;\n    private final MeterRegistry meterRegistry;\n    private volatile boolean attivo = true;\n\n    public ErrorLogDispatcher(JdbcTemplate jdbcTemplate, int queueCapacity,\n            ObjectProvider<MeterRegistry> meterRegistry) {\n        this.jdbcTemplate = jdbcTemplate;\n        this.coda = new ArrayBlockingQueue<>(queueCapacity);"
      },
      {
        "oldText": "    private void invia(ErroreLogDto dto) {\n        try {\n            jmsTemplate.convertAndSend(destination, dto);\n        } catch (RuntimeException ex) {\n            // regola di non-riaccodamento: il messaggio e' scartato definitivamente\n            scarta();\n            logScoraggiato(\"Invio su coda errori fallito, messaggio scartato: \" + ex.getMessage());\n        }\n    }",
        "newText": "    private void salvaSuDb(ErroreLogDto dto) {\n        try {\n            Timestamp timestamp = dto.getTimestampErrore() != null\n                ? Timestamp.from(dto.getTimestampErrore().toInstant())\n                : new Timestamp(System.currentTimeMillis());\n\n            jdbcTemplate.update(SQL_INSERT, ps -> {\n                ps.setString(1, dto.getCaaMs());\n                ps.setTimestamp(2, timestamp);\n                ps.setString(3, dto.getTransactionId());\n                ps.setString(4, dto.getFlusso());\n                ps.setString(5, dto.getRuoloAttivo());\n                ps.setString(6, dto.getUtenza());\n                if (dto.getLotto() != null) {\n                    ps.setInt(7, dto.getLotto());\n                } else {\n                    ps.setNull(7, Types.NUMERIC);\n                }\n                ps.setString(8, dto.getMessaggio());\n                ps.setString(9, dto.getStackTrace());\n            });\n        } catch (RuntimeException ex) {\n            // regola di non-riaccodamento: il messaggio e' scartato definitivamente\n            scarta();\n            logScoraggiato(\"Salvataggio su tabella errori fallito, messaggio scartato: \" + ex.getMessage());\n        }\n    }"
      }
    ],
    "path": "C:\\Users\\VittorioVizzaccaro\\OneDrive - softstrategyspa\\Desktop\\inps\\nuovo progetto kpmg\\GESTIM\\implementazione\\progetto_gestim_azure\\Gestim_MS02278.FORK\\src\\main\\java\\it\\inps\\wkitms\\common\\logging\\ErrorLogDispatcher.java"
  }
}
```

##### Anti-Pattern da Evitare:
```json
// Errore: Could not find edits[0] in C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02278.FORK\src\main\java\it\inps\wkitms\common\logging\ErrorLogDispatcher.java. The oldText must match exactly including all whitespace and newlines.
```

#### 🛠️ Scheda Operativa Autodidatta: `bash` — [GENERIC_TOOL_ERROR]
> **Data Apprendimento**: 2026-10-15T17:53:51.717Z
> **Diagnosi Errore**: /usr/bin/bash: line 1: javac: command not found


Command exited with code 127

##### Regole e Parametri Corretti:
- **Regola Operativa**: Consultare le linee guida del tool 'bash'. Errore riscontrato: /usr/bin/bash: line 1: javac: command not found


Command exited with code 127.
- **Suggerimento**: Esaminare il messaggio d'errore e fornire una regola di contesto o esempio nei protocolli di supporto.

##### Esempio Few-Shot Corretto:
```json
{
  "name": "bash",
  "input": {
    "command": "cd \"C:/Users/VittorioVizzaccaro/OneDrive - softstrategyspa/Desktop/inps/nuovo progetto kpmg/GESTIM/implementazione/progetto_gestim_azure/Gestim_MS02290.FORK\" && javac -cp \"C:/Users/VittorioVizzaccaro/.m2/repository/com/h2database/h2/2.3.232/h2-2.3.232.jar\" tmp_h2test.java && java -cp \".;C:/Users/VittorioVizzaccaro/.m2/repository/com/h2database/h2/2.3.232/h2-2.3.232.jar\" tmp_h2test"
  }
}
```

##### Anti-Pattern da Evitare:
```json
// Errore: /usr/bin/bash: line 1: javac: command not found


Command exited with code 127
```

#### 🛠️ Scheda Operativa Autodidatta: `bash` — [SHELL_PERMISSION_GATED]
> **Data Apprendimento**: 2026-10-21T11:08:19.173Z
> **Diagnosi Errore**: Traceback (most recent call last):
  File "<string>", line 2, in <module>
PermissionError: [Errno 13] Permission denied: 'specifica per powerBI creazione vista.docx'


Command exited with code 1

##### Regole e Parametri Corretti:
- **Regola Operativa**: Consultare le linee guida del tool 'bash'. Errore riscontrato: Traceback (most recent call last):
  File "<string>", line 2, in <module>
PermissionError: [Errno 13] Permission denied: 'specifica per powerBI creazione vista.docx'


Command exited with code 1.
- **Suggerimento**: Il comando shell è stato bloccato dal permission-gate (whitelist comandi di sicurezza). Se il comando è sicuro (es. strumenti di build o test), estendere la whitelist in LITTLE_CODER_BASH_ALLOW.

##### Esempio Few-Shot Corretto:
```json
{
  "name": "bash",
  "input": {
    "command": "cd \"C:/Users/VittorioVizzaccaro/OneDrive - softstrategyspa/Desktop/inps/nuovo progetto kpmg/GESTIM/implementazione/progetto_gestim_azure\" && python -c \"\ndata = open('specifica per powerBI creazione vista.docx','rb').read(8)\nprint(data)\n\""
  }
}
```

##### Anti-Pattern da Evitare:
```json
// Errore: Traceback (most recent call last):
  File "<string>", line 2, in <module>
PermissionError: [Errno 13] Permission denied: 'specifica per powerBI creazione vista.docx'


Command exited with code 1
```

#### 🛠️ Scheda Operativa Autodidatta: `bash` — [FILE_OR_DIRECTORY_NOT_FOUND]
> **Data Apprendimento**: 2026-10-21T11:08:44.998Z
> **Diagnosi Errore**: Traceback (most recent call last):
  File "<string>", line 2, in <module>
FileNotFoundError: [Errno 2] No such file or directory: '/tmp/specifica_vista.docx'


Command exited with code 1

##### Regole e Parametri Corretti:
- **Regola Operativa**: Consultare le linee guida del tool 'bash'. Errore riscontrato: Traceback (most recent call last):
  File "<string>", line 2, in <module>
FileNotFoundError: [Errno 2] No such file or directory: '/tmp/specifica_vista.docx'


Command exited with code 1.
- **Suggerimento**: L'LLM ha passato un percorso inesistente. Suggerire l'uso preventivo di 'glob' o 'read' con percorsi assoluti verificati prima di operare.

##### Esempio Few-Shot Corretto:
```json
{
  "name": "bash",
  "input": {
    "command": "python -c \"\ndata = open('/tmp/specifica_vista.docx','rb').read(16)\nprint(data)\n\""
  }
}
```

##### Anti-Pattern da Evitare:
```json
// Errore: Traceback (most recent call last):
  File "<string>", line 2, in <module>
FileNotFoundError: [Errno 2] No such file or directory: '/tmp/specifica_vista.docx'


Command exited with code 1
```

---

## 17. Protocollo di Risoluzione e Validazione Iterativa (SDLC Autonomo e Agnostico)
L'obiettivo è l'identificazione, diagnosi, correzione e verifica autonoma di tutti i difetti e test falliti nel progetto target, a prescindere dal linguaggio o framework.

### Fasi Operative:
1. **Discovery & Triage**:
   - Esegui la test suite o il comando di validazione nativo del progetto (es. `mvn test`, `npm test`, `pytest`, `cargo test`) tramite `bash`.
   - Analizza i report di fallimento, i contratti violati e gli stack trace.
2. **Raggruppamento Logico e Prioritizzazione**:
   - Raggruppa i test falliti per modulo, package o componente correlato per procedere in modo ordinato e isolato.
   - Non tentare di modificare decine di file contemporaneamente: affronta un modulo/componente per volta.
3. **Ciclo di Risoluzione Chirurgica (Symbol Honesty)**:
   - Ispeziona il file di test e individua il contratto atteso.
   - Localizza la classe/funzione di produzione responsabile.
   - Applica patch minime e mirate con `edit` (10-30 righe).
   - Verifica immediatamente il singolo test o modulo correlato per confermare il fix.
4. **Verifica Globale Anti-Regressione**:
   - Riesegui l'intera test suite nativa del progetto.
   - Un task è completato SOLO quando la test suite globale è verde al 100% senza alcuna regressione introdotta.

---

## 18. Paletti Operativi Run Qwen3.8-27B (2026-11-29 — game_funding_qwen27b_q6)
> Regole e paletti estratti dagli errori di tool reali osservati in produzione per evitare ripetizioni e loop.

1. **Percorsi Linux case-sensitive e divieto di markdown `**` (`bash`, `read`, `edit`)**:
   - Verifica sempre il path reale con `glob` o `ls` prima di eseguire comandi o aprire file (es. `/home/user/Documenti/...` con la `D` maiuscola, mai `documenti`, e `web/src/...` invece di `src/...`).
   - Non inserire mai caratteri markdown/placeholder (`**`, `*`) all'interno di nomi file, percorsi, comandi shell o blocchi di codice passati ai tool (evita `SyntaxError` e `FileNotFoundError`).
2. **Match esatto su `edit` (`oldText`)**:
   - Prima di chiamare `edit`, leggi sempre le righe interessate con `read` e copia `oldText` carattere per carattere (inclusi spazi, newline e virgolette) senza alterare o riassumere il testo.
   - Se `edit` fallisce una volta per mismatch, rileggi subito il file con `read` invece di ritentare alla cieca.
3. **Analisi immagini multimodali (`read` / Vision Sidecar `:8095`)**:
   - Quando il modello ha capacità `image` abilitata e `mmproj` è attivo, usa `read` sul percorso dell'immagine (`.png`, `.jpg`, `.webp`).
   - Se il modello principale è solo-testo (es. Ornith 1.5), l'estensione `vision-sidecar` interroga automaticamente `Qwen3-VL-4B-Instruct` su `:8095` in modo stateless e ti fornisce un JSON strutturato (`elements`, `bgColor`, `textColor`, `text`, `issues`) per individuare subito il componente UI da correggere.
4. **Stop ai loop `bash` a tentativi**:
   - Dopo **2 errori consecutivi** in `bash` sullo stesso task, interrompi i tentativi alla cieca: ispeziona i file interessati con `read`, `glob` o `grep` per isolare la causa radice prima di eseguire un nuovo comando.
5. **Coerenza ESM vs CommonJS in Node.js (divieto di rinomina `.js` ↔ `.cjs` a tentoni)**:
   - Prima di scrivere o avviare script Node, leggi `"type"` nel `package.json` più vicino: se `"type": "module"`, usa `import` (mai `require(...)`). Non rinominare `server.js`/`db.js` in `.cjs` e viceversa senza aver verificato tutti gli import e gli script in `package.json`/`run.sh`.
6. **Verifica esistenza file senza `exit code 2` (`glob` / `test -e`)**:
   - Non usare `ls <file_opzionale>` a fine comando `;` in `bash` (anche con `2>/dev/null`, `ls` restituisce `exit code 2` se un file non esiste e fa scattare `tool_failures`). Usa `glob` oppure `test -e <file> && ls -la <file> || true`.
7. **Avvio server dev e probe API HTTP**:
   - Avvia server dev (`vite`, `node`) tramite `ShellStart` invece di `nohup ... & disown; sleep 4` in `bash` (evita `ConnectionRefusedError` da race condition).
   - Non usare `python3 -c` inline per ispezionare endpoint HTTP (es. `d[0]` che genera `KeyError: 0` su payload oggetto): usa `curl -sf` con polling sulla porta.
8. **Patch `edit` atomiche (1 blocco per volta su file modificati spesso)**:
   - Quando modifichi file TypeScript/JS già editati nel turno (`web/src/types.ts`, `server.js`), evita array `edits` multipli (`edits[0]`, `edits[1]`) che falliscono al primo mismatch: applica 1 blocco per chiamata dopo `read`.
9. **`BrowserEvaluate` con singola espressione o IIFE**:
   - `BrowserEvaluate` valuta lo script come espressione JS (`new Function`): non concatenare più istruzioni con `;` e un valore finale (genera `SyntaxError: Unexpected token ';'`). Usa una singola espressione oppure `(() => { ...; return ...; })()`.

#### 🛠️ Scheda Operativa Autodidatta: `bash` — [WINDOWS_SED_UNSUPPORTED]
> **Data Apprendimento**: 2026-11-29T20:53:40.398Z
> **Diagnosi Errore**: `sed: impossibile leggere src/styles.css: File o directory non esistente` (Command exited with code 2)

##### Regole e Parametri Corretti:
- **Regola Operativa**: Non usare `sed -i` per modificare file sorgente (fallisce su path relativi errati e corrompe i fine riga CRLF).
- Verifica prima il percorso reale con `glob` (es. `web/src/styles.css`) e applica la modifica esclusivamente con il tool nativo `edit` (dopo aver letto le righe con `read`).

##### Esempio Few-Shot Corretto:
```json
{
  "name": "edit",
  "input": {
    "path": "web/src/styles.css",
    "edits": [
      {
        "oldText": ".glass {\n  background: rgba(251, 191, .045);\n}",
        "newText": ".glass {\n  background: rgba(251, 191, 36, .045);\n}"
      }
    ]
  }
}
```

##### Anti-Pattern da Evitare:
```json
{
  "name": "bash",
  "input": {
    "command": "sed -i '/^\\.glass {$/,/^}$/{s/rgba(251, /rgba(251 191, .045)/}' src/styles.css"
  }
}
```

#### 🛠️ Scheda Operativa Autodidatta: `bash` — [SCRIPT_PATCHING_FORBIDDEN]
> **Data Apprendimento**: 2026-11-29T21:07:46.813Z
> **Diagnosi Errore**: `Traceback (most recent call last): File "<stdin>", line 11, in <module> TypeError: not all arguments converted during string formatting` (Command exited with code 1)

##### Regole e Parametri Corretti:
- **Stone Rule Tassativa**: VIETATO modificare codice sorgente o file di progetto usando script Python/Node/bash o replace ausiliari.
- Usare ESCLUSIVAMENTE il tool nativo `edit` per modifiche chirurgiche (10-30 righe per blocco).

##### Esempio Few-Shot Corretto:
```json
{
  "name": "edit",
  "input": {
    "path": "src/main/java/org/example/Service.java",
    "edits": [
      {
        "oldText": "    public void doAction() {\n        legacyCode();\n    }",
        "newText": "    public void doAction() {\n        updatedCode();\n    }"
      }
    ]
  }
}
```

##### Anti-Pattern da Evitare:
```json
{
  "name": "bash",
  "input": {
    "command": "python3 /tmp/fix_service.py"
  }
}
```
#### 🛠️ Scheda Operativa Autodidatta: `read` — [GENERIC_TOOL_ERROR]
> **Data Apprendimento**: 2026-11-30T15:23:40.855Z
> **Diagnosi Errore**: EISDIR: illegal operation on a directory, read

##### Regole e Parametri Corretti:
- **Regola Operativa**: Consultare le linee guida del tool 'read'. Errore riscontrato: EISDIR: illegal operation on a directory, read.
- **Suggerimento**: Esaminare il messaggio d'errore e fornire una regola di contesto o esempio nei protocolli di supporto.

##### Esempio Few-Shot Corretto:
```json
{
  "name": "read",
  "input": {
    "path": "web/src/state"
  }
}
```

##### Anti-Pattern da Evitare:
```json
// Errore: EISDIR: illegal operation on a directory, read
```

