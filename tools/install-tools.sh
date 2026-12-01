#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${HOME:-/home/$USER}"
TARGET_DIRS=("$HOME_DIR")
if [ -d "/home/user" ] && [ "$HOME_DIR" != "/home/user" ]; then
    TARGET_DIRS+=("/home/user")
fi

echo "==> Installazione strumenti Little-Coder Trio & Sys Widget Live..."

# 1. Estensioni Little-Coder (Trio Workflow, Sys Widget Live)
for TDIR in "${TARGET_DIRS[@]}"; do
    mkdir -p "$TDIR/.config/little-coder/extensions"
    cp "$DIR/extensions/"*.ts "$TDIR/.config/little-coder/extensions/"
    chown -R vik985:vik985 "$TDIR/.config/little-coder/extensions" 2>/dev/null || true
done
echo "✔ Estensioni (trio-workflow.ts, sys-widget-live.ts) copiate in ~/.config/little-coder/extensions/"

# 2. Control Center GUI, Server Manager & Launcher
for TDIR in "${TARGET_DIRS[@]}"; do
    mkdir -p "$TDIR/llm-servers"
    cp "$DIR/gui/little_coder_gui.py" "$TDIR/llm-servers/"
    chmod +x "$TDIR/llm-servers/little_coder_gui.py"
    cp "$DIR/server/llm_server_manager.py" "$TDIR/llm-servers/"
    chmod +x "$TDIR/llm-servers/llm_server_manager.py"
    cp "$DIR/server/run-server-daemon.sh" "$TDIR/llm-servers/"
    chmod +x "$TDIR/llm-servers/run-server-daemon.sh"
    cp "$DIR/launchers/"*.sh "$TDIR/llm-servers/"
    chmod +x "$TDIR/llm-servers/"*.sh
    chown -R vik985:vik985 "$TDIR/llm-servers" 2>/dev/null || true

    if [ -d "$TDIR/.local/bin" ]; then
        ln -sf "$TDIR/llm-servers/run-client-tailscale.sh" "$TDIR/.local/bin/little-coder-client" 2>/dev/null || true
        ln -sf "$TDIR/llm-servers/run-server-daemon.sh" "$TDIR/.local/bin/little-coder-daemon" 2>/dev/null || true
    fi

    if [ -d "$TDIR/Desktop" ]; then
        cp "$DIR/desktop/Little-Coder-Control-Center.desktop" "$TDIR/Desktop/"
        chmod +x "$TDIR/Desktop/Little-Coder-Control-Center.desktop"
        chown vik985:vik985 "$TDIR/Desktop/Little-Coder-Control-Center.desktop" 2>/dev/null || true
        gio set "$TDIR/Desktop/Little-Coder-Control-Center.desktop" metadata::trusted true 2>/dev/null || true
    fi
done
echo "✔ Script, GUI e Server Manager copiati in ~/llm-servers/"

# 5. Modelli di default se non presenti
if [ ! -f "$HOME_DIR/.config/little-coder/models.json" ]; then
    cp "$DIR/configs/models.example.json" "$HOME_DIR/.config/little-coder/models.json"
    echo "✔ models.json iniziale creato da template."
fi

echo "==> Installazione completata con successo!"
