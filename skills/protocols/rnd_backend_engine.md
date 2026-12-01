---
name: rnd-backend-engine
type: protocol
topic: rnd-backend-engine-mi50-gfx906-llamacpp
triggers: [/rnd, /be-engine, /mi50-opt, /kernel-opt]
keywords: [mi50, gfx906, llamacpp, ggml, kernel, rocm, hip, mmvq, fattn, mtp, qwen3.8, benchmark, sprint, changelog]
when_to_use: for R&D tasks on llama.cpp inference backend on AMD MI50 GPU
context: inline
token_cost: 220
requires_tools: [read, edit, write, bash]
user_invocable: true
---

# 🚀 Protocollo R&D Backend Engine (ROCm / gfx906 / llama.cpp)

## 1. Vincolo Single-GPU & Protocollo Batch-Optimization
- L'LLM coder gira sulla stessa AMD MI50 32GB target: **VIETATO LANCIARE INFERENZA 27B DALL'AGENTE**.
- **Sprint a 3-4 Patch:** Ogni rilascio implementa 3 o 4 ottimizzazioni sinergiche distinte.
- **Toggle Runtime Env-Var:** Ciascuna patch DEVE possedere una guardia `getenv("GGML_MI50_OPT_...")` con default attivo (`1`).
- **Compilazione CPU:** `cmake --build build-rocm --target llama-server -j 12`.

## 2. Flusso dei Ruoli a Ciclo Chiuso (Telemetria Benchmark)
- **PLANNER (Step 0):** Legge `benchmarks/rnd_bench_history.tsv` e `RND_CHANGELOG.md`. Analizza il delta % di PP e TG della run precedente e formula il nuovo pacchetto correggendo il tiro.
- **DEVELOPER:** Modifiche chirurgiche C++/HIP (10-30 righe per `edit`) nel fork locale `milpster-llama.cpp-mi50`.
- **TESTER / CRITIC:** 
  1. *Pre-Release:* Verifica compilazione pulita, assenza di register spilling (`VGPR <= 64`, zero scratch spilling), presenza dei toggle env-var e aggiornamento di `RND_CHANGELOG.md`.
  2. *Post-Benchmark:* Legge l'ultima riga del TSV generata dal benchmark offline, calcola delta % PP e TG, e valida il guadagno prestazionale o emette `KO_PACKET` di regressione.
- **AUTODIDATTA:** Consolida le lezioni hardware su Vega 20 (`gfx906`) in `PROJECT_GUIDELINES.md`.

## 3. Benchmark Offline e Log Storico Unificato
- Script di test ad-hoc (lanciato dall'utente ad agente a riposo):
  ```bash
  ./scripts/rnd_benchmark_mi50.sh --sprint SPRINT_XX --patch "nome_patch" --env-vars "GGML_MI50_OPT_...=1"
  ```
- File storico unico: `benchmarks/rnd_bench_history.tsv`.
