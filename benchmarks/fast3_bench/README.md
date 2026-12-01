# Fast3-Bench: Rapid 3-Fault Microservice Testbed

Alternativa agile e leggera al benchmark PetClinic a 22 bug. Progettato per cicli di sviluppo, ottimizzazione e validazione rapidi (< 1.5s per esecuzione dei test, < 3 minuti per ciclo agente).

---

## Panoramica

Mentre PetClinic richiede pesanti tempi di build JVM/Maven (30–60 secondi a ciclo) e disperde l'attenzione del modello su 22 bug in oltre 24.000 token di contesto, **Fast3-Bench** isola i 3 archetipi industriali più frequenti e complessi in un micro-codebase (~900 LOC in Python nativo con zero dipendenze esterne):

| Bug ID | Dominio | File Sorgente | Descrizione del Difetto |
| :--- | :--- | :--- | :--- |
| **Bug 1** | **Concorrenza & Stato** | `src/booking_service.py` | **TOCTOU Race Condition:** Finestra di gara asincrona tra il controllo disponibilità e il decremento di capacità; sotto carico concorrente causa overbooking e capacità negativa. |
| **Bug 2** | **Finanza & Contratti** | `src/billing_bridge.py` | **Precisione IEEE-754 & DTO Drop:** Calcolo monetario con tipi `float` che perde centesimi su aliquote multiple; serializzazione DTO che scarta `trace_id` e `client_vat_number`. |
| **Bug 3** | **Resilienza & Risorse** | `src/downstream_notifier.py` | **Cascade Retry Storm & Socket Leak:** Retry cieco su errori client HTTP 422 senza backoff; mancato rilascio dei descrittori di connessione (`active_connections`). |

---

## Utilizzo Rapido

### 1. Esecuzione dei Test
```bash
python3 benchmarks/fast3_bench/run_tests.py
```
Oppure tramite unittest standard:
```bash
python3 -m unittest discover -s benchmarks/fast3_bench/tests -p "test_*.py"
```

### 2. Ripristino Baseline Buggata (< 50ms)
Per ripristinare i tre file sorgente al loro stato buggato originale:
```bash
python3 benchmarks/fast3_bench/reset_testbed.py
```

---

## Metriche di Efficienza

- **Tempo Esecuzione Suite:** ~0.08 – 0.12 secondi (Budget: < 1.5s).
- **Tempo di Reset:** ~15 millisecondi.
- **Dipendenze Esterne:** 0 (utilizza solo libreria standard Python: `asyncio`, `unittest`, `decimal`).
- **Dimensione Contesto:** ~1.200 token totali.
