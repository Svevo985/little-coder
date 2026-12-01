# install_gateway_windows.ps1
# Installa il gateway come servizio Windows usando NSSM (Non-Sucking Service Manager),
# con priorità bassa per non impattare il lavoro sul portatile.
#
# Prerequisiti:
#   1. Python 3.11+ installato, venv creato in .\.venv con `pip install -r requirements.txt`
#   2. NSSM scaricato da https://nssm.cc/download ed estratto (nssm.exe nel PATH o accanto a questo script)
#   3. Tailscale già installato e attivo (tailscale.exe nel PATH)
#
# Esecuzione: aprire PowerShell come Amministratore ed eseguire questo script.

$ErrorActionPreference = "Stop"

$ServiceName   = "LittleCoderGateway"
$ProjectDir    = "C:\little-coder-gateway"          # <-- adatta al tuo percorso reale
$VenvPython    = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$UvicornArgs   = "-m uvicorn gateway_main:app --host $(& tailscale ip -4 | Select-Object -First 1) --port 8787 --workers 1 --no-access-log"

# Variabili d'ambiente necessarie al gateway (FCM + comando little_coder)
$EnvVars = @{
    LC_FIREBASE_SA          = "$ProjectDir\firebase-sa.json"
    LC_FIREBASE_PROJECT_ID  = "little-coder-remote"
    LC_CMD                  = "little-coder.exe"     # comando reale del tuo agente
    LC_PORT                 = "8787"
}

# Installazione servizio
nssm install $ServiceName $VenvPython $UvicornArgs
nssm set $ServiceName AppDirectory $ProjectDir

# Priorità bassa per non rubare CPU/RAM al lavoro (equivalente di Nice su Linux)
nssm set $ServiceName AppPriority BELOW_NORMAL_PRIORITY_CLASS

# Riavvio automatico in caso di crash, ma non in loop stretto
nssm set $ServiceName AppExit Default Restart
nssm set $ServiceName AppRestartDelay 5000

# Variabili d'ambiente
foreach ($k in $EnvVars.Keys) {
    nssm set $ServiceName AppEnvironmentExtra "$k=$($EnvVars[$k])"
}

# Avvio solo dopo il login (Tailscale deve essere già connesso)
nssm set $ServiceName Start SERVICE_AUTO_START

# Regola firewall: apri la porta SOLO sull'interfaccia Tailscale, non su tutte le reti
$tsIp = (tailscale ip -4 | Select-Object -First 1)
New-NetFirewallRule -DisplayName "LittleCoderGateway-Tailscale" `
    -Direction Inbound -Protocol TCP -LocalPort 8787 `
    -RemoteAddress "100.64.0.0/10" -Action Allow | Out-Null

nssm start $ServiceName

Write-Host "Servizio installato. Verifica con: nssm status $ServiceName"
Write-Host "IP Tailscale del gateway: $tsIp"
