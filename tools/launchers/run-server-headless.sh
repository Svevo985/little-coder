#!/usr/bin/env bash
# ==============================================================================
# run-server-headless.sh
# Avvia llama-server su ROCm GPU esponendolo su rete Tailscale (0.0.0.0:8081)
# ==============================================================================
set -e

MODEL_PATH="${1:-$HOME/models/Gemma-4-E4B-Uncensored-HauhauCS-Aggressive-Q6_K_P.gguf}"
PORT="${2:-8081}"
CTX="${3:-32768}"
NGL="${4:-999}"

DEFAULT_LLAMA_SERVER="$HOME/Documenti/llama.cpp-hip/build/bin/llama-server"

export OMP_NUM_THREADS="12"
export OMP_PROC_BIND="close"
export OMP_PLACES="cores"
export HSA_OVERRIDE_GFX_VERSION="10.1.0"
export HIP_VISIBLE_DEVICES="0"

echo "======================================================================"
echo " 🖥️ AVVIO SERVER LLM ROCm HIP (Host Tailscale: 0.0.0.0:$PORT)"
echo "======================================================================"
echo "Modello: $MODEL_PATH"
echo "Contesto: $CTX | NGL: $NGL"
echo "----------------------------------------------------------------------"

exec "$DEFAULT_LLAMA_SERVER" \
    -m "$MODEL_PATH" \
    --alias "$(basename "$MODEL_PATH")" \
    --device "ROCm0" \
    -ngl "$NGL" \
    -c "$CTX" \
    --host "0.0.0.0" \
    --port "$PORT" \
    --flash-attn on \
    --metrics \
    --parallel 1 \
    -t 12 --threads-batch 12 \
    --batch-size 512 --ubatch-size 256 \
    --no-mmap
