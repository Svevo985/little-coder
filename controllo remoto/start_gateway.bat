@echo off
setlocal
echo ======================================================================
echo  🚀 AVVIO LITTLE CODER REMOTE GATEWAY (Protocollo RPC - FastAPI)
echo ======================================================================

cd /d "%~dp0"

REM Trova l'IP di Tailscale
for /f "tokens=*" %%i in ('tailscale ip -4 2^>nul') do (
    set TAILSCALE_IP=%%i
    goto :got_ip
)
:got_ip

if "%TAILSCALE_IP%"=="" (
    set "HOST_IP=0.0.0.0"
    echo ⚠️ Tailscale non rilevato. Avvio su 0.0.0.0:8787
) else (
    set "HOST_IP=%TAILSCALE_IP%"
    echo 🌐 IP Tailscale Rilevato: %TAILSCALE_IP%
)

echo 📁 Directory lavoro: %CD%
echo 🌐 Web Client Cellulare (Tailscale): http://%TAILSCALE_IP%:8787/
echo 💻 Web Client Locale:                http://localhost:8787/
echo 🚀 Avvio uvicorn su 0.0.0.0:8787 ...
echo ----------------------------------------------------------------------
echo Per creare una nuova sessione e visualizzare il QR Code di pairing,
echo esegui in un'altra finestra terminale:
echo   python pair_session.py
echo ----------------------------------------------------------------------

set "PYTHONPATH=."
python -m uvicorn gateway_main:app --app-dir . --host 0.0.0.0 --port 8787 --workers 1

pause
