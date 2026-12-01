#!/usr/bin/env bash
# ==============================================================================
# run-little-coder-dynamic.sh
# Avvio dinamico di llama.cpp e Little-Coder (Senza Benchmark)
# Con workflow Trio: Planner -> Coder -> Critic integrato
# ==============================================================================

export PATH="/home/user/.nvm/versions/node/v24.17.0/bin:$HOME/.local/bin:$HOME/.npm-global/bin:$PATH"
set -Eeuo pipefail

LM_MODELS="$HOME/.lmstudio/models"
LLAMA_SERVER="$HOME/Documenti/llama.cpp-hip/build/bin/llama-server"
LOG_ROOT="$HOME/llm-logs"
PORT=8081
HOST=127.0.0.1
CTX=32768
THREADS=12
MAX_OUTPUT=4096

mkdir -p "$LOG_ROOT"

C_RESET='\033[0m'; C_RED='\033[1;31m'; C_GREEN='\033[1;32m'; C_YELLOW='\033[1;33m'; C_CYAN='\033[1;36m'; C_BOLD='\033[1m'
step() { printf '\n%b==> %s%b\n' "$C_CYAN" "$*" "$C_RESET"; }
ok() { printf '%b[OK]%b %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '%b[WARN]%b %s\n' "$C_YELLOW" "$C_RESET" "$*" >&2; }
die() { printf '%b[ERRORE]%b %s\n' "$C_RED" "$C_RESET" "$*" >&2; exit 1; }

SERVER_PID=''
SPAWNED_SERVER=0

cleanup() {
  local rc=$?
  trap - EXIT INT TERM
  if [[ "$SPAWNED_SERVER" -eq 1 ]] && [[ -n "$SERVER_PID" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    echo
    echo "[INFO] Chiusura server llama.cpp (PID: $SERVER_PID)..."
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  exit "$rc"
}
trap cleanup EXIT INT TERM

find_models() {
  mapfile -t MODEL_FILES < <(find "$LM_MODELS" -type f -name '*.gguf' \
    ! -iname 'ggml-vocab-*' \
    ! -iname '*drafter*' \
    ! -iname '*draft*' \
    ! -iname '*embed*' \
    ! -iname '*embedding*' \
    -printf '%p\n' 2>/dev/null | sort)
  ((${#MODEL_FILES[@]})) || die "Nessun modello GGUF trovato in $LM_MODELS"
}

choose_model() {
  step "Scegli il modello GGUF per little-coder"
  local i=1 f size
  for f in "${MODEL_FILES[@]}"; do
    size=$(du -h "$f" | awk '{print $1}')
    printf '  %2d) %-7s %s\n' "$i" "$size" "${f#$LM_MODELS/}"
    ((i++))
  done
  echo
  read -r -p "Numero modello [1-${#MODEL_FILES[@]}]: " SELECTED
  [[ "$SELECTED" =~ ^[0-9]+$ ]] || die "Devi inserire un numero valido"
  (( SELECTED >= 1 && SELECTED <= ${#MODEL_FILES[@]} )) || die "Scelta fuori intervallo"
  MODEL_PATH="${MODEL_FILES[$((SELECTED-1))]}"
  MODEL_FILE="$(basename "$MODEL_PATH")"
  MODEL_STEM="${MODEL_FILE%.gguf}"
  MODEL_ID="$(printf '%s' "$MODEL_STEM" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+|-+$//g')"
  ok "Selezionato: $MODEL_FILE ($MODEL_ID)"
}

update_little_coder_config() {
  local config_dir="$HOME/.config/little-coder"
  local config="$config_dir/models.json"
  mkdir -p "$config_dir"
  MODEL_ID="$MODEL_ID" ENDPOINT="$ENDPOINT" CTX="$CTX" MAX_OUTPUT="$MAX_OUTPUT" CONFIG="$config" python3 - <<'PY'
import json, os
p = os.environ['CONFIG']
model_id = os.environ['MODEL_ID']
endpoint = os.environ['ENDPOINT']
ctx = int(os.environ['CTX'])
max_output = int(os.environ['MAX_OUTPUT'])
try:
    with open(p, encoding='utf-8') as f:
        cfg = json.load(f)
except FileNotFoundError:
    cfg = {}
providers = cfg.setdefault('providers', {})
provider = providers.setdefault('llamacpp', {})
provider.update({'api': 'openai-completions', 'baseUrl': endpoint, 'apiKey': 'local'})
models = provider.setdefault('models', [])
entry = {
    'id': model_id,
    'name': f'{model_id} local llama.cpp',
    'reasoning': True,
    'input': ['text'],
    'contextWindow': ctx,
    'maxTokens': max_output,
    'cost': {'input': 0, 'output': 0, 'cacheRead': 0, 'cacheWrite': 0},
}
for i, existing in enumerate(models):
    if existing.get('id') == model_id:
        models[i] = entry
        break
else:
    models.append(entry)
cfg['default'] = f'llamacpp/{model_id}'
with open(p, 'w', encoding='utf-8') as f:
    json.dump(cfg, f, indent=2)
    f.write('\n')
PY
}

echo "============================================================"
echo "      LITTLE-CODER: AVVIO DINAMICO MODELLI LOCALI           "
echo "  Metodologia: Planner (1) -> Coder (2) -> Critic (3)       "
echo "============================================================"

# Controllo server già attivo
ALREADY_PORT=""
if curl -fsS "http://127.0.0.1:8080/v1/models" >/dev/null 2>&1; then
  ALREADY_PORT="8080"
elif curl -fsS "http://127.0.0.1:8081/v1/models" >/dev/null 2>&1; then
  ALREADY_PORT="8081"
fi

USE_EXISTING="n"
if [[ -n "$ALREADY_PORT" ]]; then
  EXISTING_MODEL=$(curl -s "http://127.0.0.1:${ALREADY_PORT}/v1/models" | grep -o '"id":"[^"]*"' | head -n 1 | cut -d'"' -f4 || echo "attivo")
  echo
  echo "Trovato server llama.cpp già attivo su porta $ALREADY_PORT ($EXISTING_MODEL)"
  read -r -p "Vuoi collegarti a questo server già attivo? [S/n]: " RESP
  RESP="${RESP:-S}"
  if [[ "$RESP" =~ ^[sSyY]$ ]]; then
    USE_EXISTING="s"
    PORT="$ALREADY_PORT"
    ENDPOINT="http://$HOST:$PORT/v1"
    MODEL_ID=$(basename "$EXISTING_MODEL" .gguf | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+|-+$//g')
    ok "Utilizzo server esistente su porta $PORT ($MODEL_ID)"
    update_little_coder_config
  fi
fi

if [[ "$USE_EXISTING" != "s" ]]; then
  # Libera porta 8081 se occupata
  if command -v fuser >/dev/null 2>&1; then
    PIDS="$(fuser -n tcp 8081 2>/dev/null || true)"
    if [[ -n "$PIDS" ]]; then
      echo "[INFO] Libero porta 8081 (PID: $PIDS)..."
      kill $PIDS 2>/dev/null || true
      sleep 2
    fi
  fi

  find_models
  choose_model
  ENDPOINT="http://$HOST:$PORT/v1"
  update_little_coder_config

  SERVER_LOG="$LOG_ROOT/littlecoder-llamacpp-$(date +%Y%m%d-%H%M%S).log"
  step "Avvio llama.cpp per il modello $MODEL_ID"

  export OMP_NUM_THREADS="$THREADS"
  export OMP_PROC_BIND=close
  export OMP_PLACES=cores
  export HSA_OVERRIDE_GFX_VERSION=10.1.0
  export HIP_VISIBLE_DEVICES=0

  if [[ "$MODEL_FILE" == *"Ornith-1.5-35B"* ]]; then
    echo "[INFO] Profilo Ornith 35B MoE ottimizzato (ngl 35, n-cpu-moe 29)"
    "$LLAMA_SERVER" \
      -m "$MODEL_PATH" \
      --device ROCm0 -sm none -mg 0 -ngl 35 \
      -t 6 --threads-batch 6 \
      -c "$CTX" -b 1024 -ub 512 \
      -ctk q4_0 -ctv q4_0 \
      -n -1 -fit off -np 1 \
      --flash-attn on --n-cpu-moe 29 \
      --reasoning-budget 1500 \
      --metrics \
      --host "$HOST" \
      --port "$PORT" \
      >"$SERVER_LOG" 2>&1 &
  else
    echo "[INFO] Profilo GPU ROCm completo (ngl 999)"
    "$LLAMA_SERVER" \
      -m "$MODEL_PATH" \
      --device ROCm0 \
      --n-gpu-layers 999 \
      --ctx-size "$CTX" \
      --parallel 1 \
      --threads "$THREADS" \
      --threads-batch "$THREADS" \
      --batch-size 512 \
      --ubatch-size 256 \
      --flash-attn on \
      --cache-type-k q8_0 \
      --cache-type-v q8_0 \
      --no-mmap \
      --metrics \
      --host "$HOST" \
      --port "$PORT" \
      >"$SERVER_LOG" 2>&1 &
  fi
  SERVER_PID=$!
  SPAWNED_SERVER=1

  echo "Attendo che il modello sia caricato in memoria..."
  for _ in $(seq 1 180); do
    if curl -fsS "$ENDPOINT/models" >/dev/null 2>&1; then
      ok "llama.cpp pronto su $ENDPOINT (PID $SERVER_PID)"
      break
    fi
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then
      tail -n 30 "$SERVER_LOG" || true
      die "llama.cpp si e' interrotto durante il caricamento"
    fi
    sleep 2
  done
fi

step "Pronto per lanciare little-coder"
echo "Comandi metodologici integrati disponibili all'interno:"
echo "  /workflow      - Mostra lo stato del loop Trio"
echo "  /planner [cmd] - Avvia il Planner (scomposizione & criteri di accettazione)"
echo "  /coder   [cmd] - Avvia il Coder (implementazione rigorosa del piano)"
echo "  /critic  [cmd] - Avvia il Critic (esecuzione test via bash, review e verdetto)"
echo "  /reset-trio    - Resetta il ciclo al Round 1"
echo

read -r -p "Cartella di lavoro per il progetto [INVIO per $PWD]: " TARGET_DIR
TARGET_DIR="${TARGET_DIR:-$PWD}"
mkdir -p "$TARGET_DIR"
cd "$TARGET_DIR"

export LLAMACPP_BASE_URL="$ENDPOINT"
export LLAMACPP_API_KEY="local"
export LITTLE_CODER_BASH_ALLOW="git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,pip,pip3,pytest,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,sed,cat,echo"

ok "Avvio sessione little-coder in $TARGET_DIR con modello llamacpp/$MODEL_ID"
little-coder --model "llamacpp/$MODEL_ID" --approve
