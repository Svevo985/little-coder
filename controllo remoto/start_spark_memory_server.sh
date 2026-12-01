#!/bin/bash
# ==============================================================================
# SPARK-X2.5-4B-Q8 - MEMORY & COMPACTION SERVER (PORTA 8090)
# Scheda: AMD Radeon Instinct MI50 (32GB HBM2 - ROCm gfx906)
# ==============================================================================
PORT="${PORT:-8090}"
CTX="${CTX_SIZE:-32768}"
BIN="/home/user/Documenti/llama.cpp-3-esperimenti-rnd/milpster-llama.cpp-mi50/build-rocm/bin/llama-server"
MODEL="/home/user/.lmstudio/models/Local/Spark-X2.5-4B-Q8/Spark-X2.5-4B-Q8_0.gguf"
LOG_FILE="/home/user/Documenti/spark_memory_server.log"
echo "⚡ [SPARK MEMORY] Avvio Spark-X2.5 4B Q8 su porta $PORT con ${CTX} token di contesto..."
fuser -k "${PORT}/tcp" 2>/dev/null || true
pkill -f "port ${PORT}" 2>/dev/null || true
sleep 1
export HSA_OVERRIDE_GFX_VERSION=9.0.6
export HIP_VISIBLE_DEVICES=0
export HIP_GRAPH=0
export AMD_LOG_LEVEL=0
mkdir -p /tmp/spark_slots
nohup "$BIN"   -m "$MODEL"   --alias "Spark-X2.5-4B-Q8_0.gguf,Spark-X2.5-4B,spark-memory,default"   --host 0.0.0.0 --port "$PORT"   --gpu-layers 99   --ctx-size "$CTX"   --flash-attn on   -ctk q4_0 -ctv q4_0   --threads 4   --batch-size 1024 --ubatch-size 512   --parallel 1   --slot-save-path "/tmp/spark_slots"   --metrics   </dev/null >"$LOG_FILE" 2>&1 &
PID=$!
disown "$PID" 2>/dev/null || true
echo "Spark Memory Server avviato con PID: $PID (Porta $PORT)"
