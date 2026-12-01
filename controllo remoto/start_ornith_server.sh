#!/bin/bash
# ==============================================================================
# ORNITH-1.5-35B-A3B - SERVER LLM PRINCIPALE (PORTA 8085)
# Scheda: AMD Radeon Instinct MI50 (32GB HBM2 - ROCm gfx906)
# Contesto: 254.000 token (KV cache Q4_0 Flash-Attn ~2.5GB + 20GB pesi = ~22.5GB VRAM)
# ==============================================================================

PORT=8085
CTX=254000
BIN="/home/user/Documenti/llama.cpp-3-esperimenti-rnd/milpster-llama.cpp-mi50/build-rocm/bin/llama-server"
MODEL="/home/user/.lmstudio/models/Local/Ornith-1.5-35B-A3B-MXFP4_MOE_Q8_0_F16-Imatrix/Ornith-1.5-35B-A3B-MXFP4_MOE_Q8_0_F16-Imatrix.gguf"
LOG_FILE="/home/user/Documenti/ornith_server.log"

echo "⚡ [ORNITH 35B] Avvio Ornith 1.5 35B su porta $PORT con ${CTX} token di contesto..."

# Ferma processi preesistenti solo sulla porta 8085
fuser -k 8085/tcp 2>/dev/null || true
pkill -f "port 8085" 2>/dev/null || true
sleep 1

# Frequenza sweetspot MI50 se disponibile
if command -v gpu-sweetspot >/dev/null 2>&1; then
    gpu-sweetspot 1485 2>/dev/null || true
fi

export HSA_OVERRIDE_GFX_VERSION=9.0.6
export HIP_VISIBLE_DEVICES=0
export HIP_GRAPH=1
export AMD_LOG_LEVEL=0
export GPU_MAX_HW_QUEUES=8
export HSA_XNACK=0
export GPU_SINGLE_ALLOC_PERCENT=100
export GPU_MAX_ALLOC_PERCENT=100
export HSA_ENABLE_SDMA=1
export HSA_FORCE_FINE_GRAIN_PCIE=1

if [ -f /usr/lib/x86_64-linux-gnu/libtcmalloc_minimal.so.4 ]; then
    export LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libtcmalloc_minimal.so.4
    export TCMALLOC_RELEASE_RATE=10.0
fi
export MALLOC_ARENA_MAX=2
export MALLOC_MMAP_THRESHOLD_=131072
export MALLOC_TRIM_THRESHOLD_=131072

nohup "$BIN" \
  -m "$MODEL" \
  --alias "Ornith-1.5-35B-A3B-MXFP4_MOE_Q8_0_F16-Imatrix.gguf,Ornith-1.5-35B,ornith,default" \
  --device "ROCm0" \
  --host 0.0.0.0 --port "$PORT" \
  --gpu-layers 99 \
  --ctx-size "$CTX" \
  --flash-attn on \
  -ctk q4_0 -ctv q4_0 \
  --threads 6 --threads-batch 6 \
  --batch-size 1024 --ubatch-size 512 \
  --parallel 1 \
  --metrics \
  > "$LOG_FILE" 2>&1 &

PID=$!
echo "Ornith 35B Server avviato con PID: $PID (Porta $PORT)"
echo "Log: $LOG_FILE"
