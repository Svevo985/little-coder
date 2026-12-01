# Little Coder Remote — scaffold v2 (protocollo RPC reale)

## Cosa è emerso analizzando i tuoi file

Il quadro iniziale era sbagliato su un punto essenziale, ora corretto:

- `little_coder_gui.py` è solo il **Control Center**: gestisce il server GPU remoto (llama.cpp ROCm via Tailscale, porte 8081/8082) e lancia little-coder in una finestra di terminale separata.
- **little-coder è il progetto open source di Itay Inbar**, costruito su **`pi`** (framework di Mario Zechner): un eseguibile Node.js (`bin/little-coder.mjs`) con TUI interattiva, non uno script Python tuo. Il tuo lavoro personale ("Trio Loop" Planner/Coder/Critic) vive come estensioni TypeScript in `.pi/extensions/` sopra questo motore.
- **`little-coder.mjs` spawna `pi` con `stdio:'inherit'`**: eredita stdin/stdout dal processo chiamante invece di intercettarli. Questo è il dettaglio che rende possibile tutto: se lanciamo `little-coder --mode rpc --model X` dal nostro gateway con stdin/stdout in pipe, otteniamo un canale JSONL diretto con `pi`, **con tutte le tue estensioni Trio già caricate esattamente come nell'uso normale** (il launcher le compone lui prima di eseguire `pi`).
- Il protocollo RPC è confermato riga per riga da `rpc_client.py` (il client Python che il progetto stesso usa per i benchmark automatizzati): JSONL bidirezionale con eventi tipizzati (`message_update`, `tool_execution_start/end`, `agent_end`) e richieste interattive `extension_ui_request` con `method: confirm|input|select|editor|notify` — il `confirm` è esattamente il gate di permesso Write/Edit di pi che ti serve per le notifiche.
- Il flag `--approve` che usavi nello script GUI **va omesso quando lanci via gateway**: forza `pi` ad auto-accettare ogni `confirm`, il che eliminerebbe proprio l'evento che vogliamo intercettare per notificarti.

## File prodotti — stato aggiornato

### Gateway (Windows, sul laptop)

| File | Cosa fa | Stato |
|---|---|---|
| `gateway_main.py` (v2) | Lancia `little-coder --mode rpc --model <model>` (senza `--approve`), parla JSONL nativo con pi: inoltra `message_update`→testo streaming, `tool_execution_start/end`→chiamate/tool, e soprattutto intercetta ogni `extension_ui_request` (confirm/input/select) mettendola in attesa e girandola al telefono come evento `permission_request`. Risponde a pi solo dopo il tuo tap, con timeout di sicurezza a 30 minuti che **nega di default** (mai auto-approvare per timeout) | Riscritto sul protocollo reale, pronto per un primo test |
| `requirements.txt` | Dipendenze Python | Invariato, va bene |
| `install_gateway_windows.ps1` | Installazione come servizio Windows via NSSM | Da adattare: l'`AppEnvironmentExtra` deve includere `LC_BIN` (percorso a `little-coder-2.cmd` o `little-coder.mjs`), e il comando di pairing ora richiede anche `model` e `workdir` come parametri |

### Android (invariato in questa fase)

`WebSocketManager.kt`, `FcmMessagingService.kt`, `PairingActivity.kt` restano validi così come sono: il tipo di evento `permission_request` che ricevono oggi (con `id`+`summary`) è compatibile con quanto ora invia il gateway v2. Non serve toccarli per il caso `confirm` (approva/nega binario). Andranno estesi in un secondo momento per gestire `method: select` (scelta multipla) e `method: input` (testo libero), che oggi il client Android gestisce implicitamente solo come approva/nega — vedi "Cosa manca" sotto.

## Come cambia l'avvio di una sessione

Prima (uso normale, desktop): `little_coder_gui.py` prepara l'ambiente e lancia `little-coder --model X --guidelines skill.md --approve` in un terminale interattivo — tu vedi la TUI e premi Invio/y quando serve.

Ora (uso da remoto): il gateway chiama `POST /api/pair` passando `model` e `workdir`; la `Session` lancia internamente `little-coder --mode rpc --model X` con `LITTLE_CODER_GUIDELINES_FILE` impostata come variabile d'ambiente (il launcher la legge direttamente, non serve passare `--guidelines`) — **senza `--approve`**. Ogni Write/Edit che normalmente ti chiederebbe conferma nella TUI ora arriva come notifica sul telefono.

## Cosa manca — aggiornato con le nuove scoperte

**Bloccanti, da verificare empiricamente prima di fidarsi del gateway:**

1. **Comando di stop**: il protocollo RPC documentato in `rpc_client.py` non mostra un messaggio esplicito tipo `{"type":"cancel"}`. Il gateway oggi manda `SIGINT` al processo (equivalente di ctrl+c nella TUI), ma non ho conferma che interrompa il turno corrente senza killare l'intera sessione pi — **da testare con un prompt lungo e verificare cosa succede**.
2. **Comportamento di `LITTLE_CODER_BASH_ALLOW` in modalità `--mode rpc`**: nella tua GUI imposti una whitelist ampia di comandi shell in modalità "auto" (bloccati silenziosamente se non in whitelist, senza prompt). Se vuoi che *ogni* comando shell generi una notifica di permesso (non solo Write/Edit), devi impostare `LITTLE_CODER_PERMISSION_MODE=manual` nell'ambiente della sessione — ma questo significa una notifica per ogni singolo comando bash, potenzialmente molto rumoroso. Da decidere: lascio "auto" (solo i Write/Edit generano notifica) o preferisci "manual" (tutto notifica)?
3. Ancora da scrivere: `SessionStore` e `ChatActivity` lato Android (non sono cambiate rispetto a prima, restano da fare).

**Setup infrastruttura (invariato):**

4. Progetto Firebase (google-services.json + service account) — non ancora creato.
5. `AndroidManifest.xml` — non creato.
6. NSSM su Windows + percorsi reali in `install_gateway_windows.ps1`.

**Da estendere in futuro (non bloccante per un primo test):**

7. Gestione lato Android di `method: select` (mostrare le opzioni, non solo approva/nega) e `method: input` (campo di testo libero) nelle notifiche — oggi il codice Kotlin gestisce bene solo il caso binario `confirm`.
8. Capire cosa fa esattamente il flag `--approve` a livello di `pi` (non è documentato nei file che ho letto finora, solo osservato in uso) — utile se un giorno vuoi un "modalità silenziosa" anche da remoto.

## Prossimo passo consigliato

Prima di costruire altro, ti conviene fare un test minimale a mano: lancia `little-coder --mode rpc --model <il-tuo-modello>` da un terminale con stdin/stdout rediretti su file, mandagli un prompt che tocca un file (per attivare un `confirm`), e verifica che l'evento `extension_ui_request` arrivi nel formato che mi aspetto. Se il formato reale diverge anche di poco da quello di `rpc_client.py` (versioni diverse di pi possono cambiare i nomi dei campi), è meglio scoprirlo ora con un test isolato che debuggare dentro tutto lo stack gateway+Android insieme.
