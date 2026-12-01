#!/bin/bash
# ==============================================================================
# STOP INFRASTRUCTURE: ARRESTO QWEN 3.8 27B (:8085) E QWEN 3.5 2B MEMORIA (:8090)
# ==============================================================================
echo "🛑 [STOP] Arresto server LLM su porte 8085 e 8090..."
fuser -k 8085/tcp 2>/dev/null || true
fuser -k 8090/tcp 2>/dev/null || true
pkill -f "port 8085" 2>/dev/null || true
pkill -f "port 8090" 2>/dev/null || true
sleep 1
echo "✅ Infrastruttura arrestata e VRAM liberata."
rocm-smi --showmeminfo vram
