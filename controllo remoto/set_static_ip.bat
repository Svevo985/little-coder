@echo off
:: Verifica se lo script e' gia' eseguito con privilegi di amministratore
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [INFO] Richiesta permessi di amministratore...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process cmd.exe -ArgumentList '/k \"\"%~f0\"\"' -Verb RunAs"
    exit /b
)

:: Esecuzione comandi di rete con permessi di amministratore
echo [INFO] Configurazione IP statico in corso...
netsh interface ipv4 set address name="Wi-Fi" static 192.168.1.101 255.255.255.0 192.168.1.254
echo [INFO] Configurazione DNS primario (Cloudflare 1.1.1.1)...
netsh interface ipv4 set dns name="Wi-Fi" static 1.1.1.1
echo [INFO] Configurazione DNS secondario (Google 8.8.8.8)...
netsh interface ipv4 add dns name="Wi-Fi" 8.8.8.8 index=2

echo.
echo ==========================================================
echo  CONFIGURAZIONE COMPLETATA CON SUCCESSO!
echo  Indirizzo IP bloccato su: 192.168.1.101
echo  Gateway Iliadbox:         192.168.1.254
echo  DNS:                      1.1.1.1 e 8.8.8.8
echo ==========================================================
echo.
pause
