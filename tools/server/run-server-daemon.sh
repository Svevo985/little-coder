#!/usr/bin/env bash
# ==============================================================================
# run-server-daemon.sh
# Avvia il demone API di gestione remota GPU su 0.0.0.0:8082
# ==============================================================================
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${1:-8082}"

echo "======================================================================"
echo " 🖥️ LITTLE-CODER GPU SERVER MANAGER DAEMON"
echo "======================================================================"
echo "Ascolto su porta $PORT (Tailscale: 0.0.0.0:$PORT)"
echo "Consente ai client remoti di consultare e cambiare modello a caldo."
echo "----------------------------------------------------------------------"

exec python3 "$DIR/llm_server_manager.py" "$PORT"
