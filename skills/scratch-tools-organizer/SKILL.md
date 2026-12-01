---
name: scratch-tools-organizer
description: Organizza, cataloga e riutilizza script temporanei, tool diagnostici e utility di debug create a runtime, impedendo la dispersione di file spazzatura nella root dei progetti o nel sistema.
---

# Scratch Tools Organizer Skill

Questa skill definisce il protocollo obbligatorio di igiene e riuso del codice per qualsiasi script, utility python/bash o tool di supporto generato durante l'esecuzione dei task da Little-Coder.

---

## 1. 🛑 Regola Fondamentale: Zero Inquinamento Digitale
È **tassativamente vietato**:
- Creare script usa-e-getta (`test.py`, `check.py`, `script.sh`, `tmp.py`, `run.py`, ecc.) nella root del repository o del progetto.
- Creare script o log sparsi nella home dell'utente (`~`, `/home/...`) o sul Desktop/Scrivania.
- Riscrivere da zero uno script di verifica o diagnostica se ne esiste già uno compatibile.

---

## 2. 📁 Cartella Dedicata Obbligatoria
Tutti gli script temporanei, tool di diagnostica, estrattori dati, script di benchmark o sonde devono essere collocati esclusivamente in:
```
<PROJECT_ROOT>/scripts/scratch_tools/
```
Se la cartella non esiste, crearla immediatamente.

---

## 3. 📋 Catalogo degli Script (`INDEX.md`)
All'interno di `<PROJECT_ROOT>/scripts/scratch_tools/` deve esistere un file di indice denominato **`INDEX.md`**.

Ogni volta che viene creato o aggiornato uno script, l'agente **deve obbligatoriamente registrare** o aggiornare una riga nel catalogo con il seguente formato:

```markdown
# 🛠️ Catalogo Scratch Tools & Utility di Diagnostica

| Script | Linguaggio | Scopo / Funzione | Comando di Esecuzione | Dipendenze | Creato/Testato |
|---|---|---|---|---|---|
| `check_gpu_telemetry.py` | Python 3 | Legge telemetria ROCm / HBM2 / clock | `python3 scripts/scratch_tools/check_gpu_telemetry.py` | rocm-smi | 2026-11-13 |
| `read_session_thinking.py` | Python 3 | Estrae blocchi di reasoning da log JSONL | `python3 scripts/scratch_tools/read_session_thinking.py <path>` | json, glob | 2026-11-13 |
```

---

## 4. 🔄 Flusso di Lavoro Prima di Scrivere Nuovo Codice di Supporto
Prima di generare qualsiasi script di test o ispezione:
1. **CONSULTA L'INDICE**: Leggi `scripts/scratch_tools/INDEX.md` (o fai un `ls scripts/scratch_tools/`).
2. **VERIFICA IL RIUSO**: Se esiste già un tool con funzioni identiche o estendibili, **riutilizza quello esistente** passando i parametri opportuni.
3. **SALVA E REGISTRA**: Se è necessario un nuovo script:
   - Assegna un nome descrittivo e auto-esplicativo (es. `inspect_llama_kv.py`, `parse_benchmark_tsv.py`, no nomi vaghi).
   - Aggiungi commenti chiari che spiegano input e output attesi.
   - Registra immediatamente il nuovo script nel file `INDEX.md`.
