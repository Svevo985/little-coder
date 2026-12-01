#!/bin/bash
# ==============================================================================
# MASTER INFRASTRUCTURE STARTER:
# 1. QWEN 3.8 27B Q4_0 + MTP (:8085) - 256k CONTESTO
# 2. QWEN 3.5 2B Q4_K_M (:8090) - MEMORIA & COMPATTAZIONE (GPU MI50)
# Piattaforma: AMD Instinct MI50 (32GB HBM2 - ROCm gfx906)
# ==============================================================================
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CTX_TARGET="${1:-${CTX_SIZE:-131072}}"

echo "======================================================================"
echo " 🚀 AVVIO INFRASTRUTTURA REMOTA LLM COMPLETA (MI50 32GB VRAM)"
echo "    1. Modello Primario: Qwen 3.8 27B Q4_0 + MTP (:8085) - ${CTX_TARGET} Contesto"
echo "    2. Modello Memoria : Qwen 3.5 2B Q4_K_M       (:8090) - ${CTX_TARGET} Contesto Dinamico"
echo "======================================================================"

# 1. Avvia Qwen 3.8 27B Q4_0 + MTP su porta 8085
echo "⚡ [1/2] Avvio Qwen 3.8 27B Q4_0 + MTP (${CTX_TARGET}) su porta 8085..."
NO_GUI=1 nohup /home/user/Scrivania/Ai/run_qwen3.8-27-q4.sh 8085 "$CTX_TARGET" > /home/user/Documenti/qwen_server.log 2>&1 &
sleep 3

# 2. Avvia LFM3 1.7B Server Memoria su porta 8090 (contesto allineato al primario in GPU VRAM)
echo "⚡ [2/2] Avvio LFM3 1.7B Memory Compactor (${CTX_TARGET}) su porta 8090..."
nohup /home/user/Scrivania/Ai/run_lfm3_1.7b_memory.sh 8090 "$CTX_TARGET" 99 > /home/user/Documenti/memory_server.log 2>&1 &
# Avvio Vision Sidecar CPU stateless su porta 8095 per analisi screenshot senza consumare VRAM
nohup /home/user/Scrivania/Ai/run_qwen3_vl_4b_vision_cpu.sh 8095 4096 > /home/user/Documenti/vision_cpu_server.log 2>&1 &
disown -a

echo "⏳ Attesa inizializzazione porte 8085 e 8090..."
READY=0
for i in {1..35}; do
    P8085=$(curl -s http://127.0.0.1:8085/v1/models 2>/dev/null | grep -c "id" || true)
    P8090=$(curl -s http://127.0.0.1:8090/v1/models 2>/dev/null | grep -c "id" || true)
    if [ "$P8085" -ge 1 ] && [ "$P8090" -ge 1 ]; then
        echo ""
        echo "✅ [SUCCESS] Entrambi i server (Qwen 27B a 256k + Qwen 2B Memoria) sono PRONTI E OPERATIVI!"
        READY=1
        break
    fi
    sleep 2
    echo -n "."
done
echo ""

if [ "$READY" -eq 0 ]; then
    echo "⚠️ Timeout attesa server (controlla i log su /home/user/Documenti/)."
fi

rocm-smi --showmeminfo vram
