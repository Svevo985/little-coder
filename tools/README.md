# Little-Coder Tooling & Control Center

Questo pacchetto contiene gli strumenti accessori, la GUI e le estensioni per l'esecuzione di Little-Coder con LLM locali (llama.cpp ROCm HIP) sia in modalità Server sia in modalità Client Remoto via Tailscale.

## Componenti

1. **Control Center Grafico (`gui/little_coder_gui.py`)**:
   - Supporto **Dual-Mode**:
     - 🖥️ **Server**: avvio automatico di `llama-server` su ROCm GPU con parametri ottimizzati (-ngl, contesto 32k, max out 8192, flash attention, quantizzazione KV).
     - 💻 **Client**: connessione remota al server di inferenza via Tailscale, rilevamento automatico del modello attivo, test di latenza e avvio del Trio Loop in locale.
   - Persistenza parametri per singolo modello (`models_history`).
   - Generazione automatica e sincronizzazione di `~/.config/little-coder/models.json`.

2. **Server Manager Daemon (`server/llm_server_manager.py` & `server/run-server-daemon.sh`)**:
   - Demone HTTP leggero in ascolto su porta `8082` (accessibile via Tailscale).
   - API endpoints:
     - `GET /api/models`: elenca tutti i modelli GGUF presenti fisicamente sul server (`~/.lmstudio/models`, `~/models`, ecc.) e segnala quale modello è attualmente caricato in VRAM.
     - `POST /api/start-model`: carica a caldo il modello richiesto sulla GPU ROCm con fallback intelligente (se già in VRAM lo riusa istantaneamente).
     - `POST /api/stop-model`: scarica il modello attivo e libera la VRAM GPU.
     - `GET /api/status`: restituisce lo stato del processo e l'uso di memoria.

3. **Estensione Trio Workflow (`extensions/trio-workflow.ts`)**:
   - Comandi interattivi per Little-Coder:
     - `/planner [task]` - Scomposizione requisiti, architettura e contratti di test.
     - `/coder [istruzione]` - Implementazione del codice e fix mirati.
     - `/critic [istruzione]` - Esecuzione test via bash, review di codice e verdetto finale.
     - `/workflow` - Riepilogo dello stato del ciclo.

4. **Launcher e Script (`launchers/`)**:
   - `run-client-tailscale.sh`: avvio one-liner dal PC client con selezione e avvio remoto del modello desiderato sul server.
   - `run-server-headless.sh`: avvio headless di `llama-server` su GPU ROCm.
   - `run-little-coder-dynamic.sh`: avvio con autorizzazione comandi shell read-only.

4. **Installazione rapida**:
   ```bash
   ./install-tools.sh
   ```
