<#
.SYNOPSIS
    Launcher client per Little-Coder con inferenza LLM remota via Tailscale.
.DESCRIPTION
    Architettura:
    - Little-Coder viene eseguito localmente su questo PC client Windows tramite Node.js.
    - L'inferenza primaria (llama.cpp) viene delegata via Tailscale al server GPU Linux (YOUR_TAILSCALE_IP:8085) - Qwen 3.8 27B Q4_0 + MTP (256k contesto).
    - Il compattatore di memoria (llama.cpp) risiede sulla porta 8090 della GPU MI50 - Qwen 3.5 2B Q4_K_M.
    - Se il server LLM non e' attivo, lo script contatta automaticamente l'API del manager su porta 8082 per avviare il modello predefinito in VRAM.
#>

param (
    [string]$ServerIp = "YOUR_TAILSCALE_IP",
    [int]$ServerPort = 8085,
    [int]$ManagerPort = 8082,
    [string]$DefaultModel = "Qwen3.8-27B-Q4_0"
)

# Imposta titolo console
$Host.UI.RawUI.WindowTitle = "Little-Coder - Client Remoto LLM (Tailscale)"

$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoDir

$ManagerUrl = "http://${ServerIp}:${ManagerPort}/api"
$ConfigDir = "$HOME\.config\little-coder"
$ConfigFile = "$ConfigDir\models.json"

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  LITTLE-CODER - CLIENT INFERENZA VIA TAILSCALE (QWEN 3.8 27B 256K)" -ForegroundColor Green
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host " Server IP Target  : $ServerIp (Porta preferita: $ServerPort)" -ForegroundColor Gray
Write-Host " Repository Root   : $RepoDir" -ForegroundColor Gray
Write-Host "----------------------------------------------------------------------" -ForegroundColor DarkGray

# 1. Verifica disponibilita del server LLM testando prima porta 8085, poi 8080, 8081
$candidatePorts = @($ServerPort, 8085, 8080, 8081) | Select-Object -Unique
$serverReady = $false
$modelsResp = $null

foreach ($p in $candidatePorts) {
    $testUrl = "http://${ServerIp}:${p}/v1"
    Write-Host "[*] Verifica connessione con il server LLM su $testUrl..." -NoNewline -ForegroundColor Yellow
    try {
        $resp = Invoke-RestMethod -Uri "$testUrl/models" -TimeoutSec 3 -ErrorAction Stop
        if ($resp) {
            $serverReady = $true
            $ServerPort = $p
            $BaseUrl = $testUrl
            $modelsResp = $resp
            Write-Host " [ONLINE]" -ForegroundColor Green
            break
        }
    } catch {
        Write-Host " [NON ATTIVO]" -ForegroundColor Red
    }
}

if (-not $serverReady) {
    $BaseUrl = "http://${ServerIp}:${ServerPort}/v1"
}

# 2. Se non e' attivo, tenta l'avvio automatico tramite il Manager remoto (porta 8082)
if (-not $serverReady) {
    Write-Host "[!] Server LLM non in esecuzione sulla porta $ServerPort." -ForegroundColor Yellow
    Write-Host "[*] Tentativo di avvio automatico del modello ($DefaultModel) tramite LLM Manager (porta $ManagerPort)..." -ForegroundColor Cyan
    
    try {
        $body = @{
            model_name = $DefaultModel
            port = $ServerPort
        } | ConvertTo-Json

        $startResp = Invoke-RestMethod -Uri "$ManagerUrl/start-model" -Method POST -Body $body -ContentType "application/json" -TimeoutSec 120 -ErrorAction Stop
        if ($startResp.status -eq "ready") {
            if ($startResp.port) {
                $ServerPort = $startResp.port
                $BaseUrl = "http://${ServerIp}:${ServerPort}/v1"
            }
            Write-Host "[OK] Server LLM avviato con successo su $BaseUrl!" -ForegroundColor Green
            $serverReady = $true
            $modelsResp = Invoke-RestMethod -Uri "$BaseUrl/models" -TimeoutSec 5 -ErrorAction Stop
        }
    } catch {
        Write-Host "[ERRORE] Impossibile avviare il modello tramite manager: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host "[SUGGERIMENTO] Verifica che Tailscale sia attivo ('tailscale status') e che il server GPU sia acceso." -ForegroundColor Yellow
        Read-Host "Premi INVIO per uscire..."
        exit 1
    }
}

# 2b. Verifica Memory Server dedicato Qwen 3.5 2B su GPU MI50 (porta 8090)
Write-Host "[*] Verifica Memory Server Qwen 3.5 2B (GPU porta 8090)..." -NoNewline -ForegroundColor Yellow
try {
    $memResp = Invoke-RestMethod -Uri "http://${ServerIp}:8090/v1/models" -TimeoutSec 3 -ErrorAction Stop
    if ($memResp) {
        Write-Host " [ONLINE]" -ForegroundColor Green
    }
} catch {
    try {
        $memStatus = Invoke-RestMethod -Uri "$ManagerUrl/memory-server" -Method POST -TimeoutSec 15 -ErrorAction Stop
        if ($memStatus.running -eq $true) {
            Write-Host " [AVVIATO TRAMITE MANAGER]" -ForegroundColor Green
        } else {
            Write-Host " [NON ATTIVO]" -ForegroundColor DarkYellow
        }
    } catch {
        Write-Host " [NON RAGGIUNGIBILE]" -ForegroundColor DarkYellow
    }
}

# 3. Estrazione del modello attivo servito da llama.cpp
try {
    if ($modelsResp.data -and $modelsResp.data.Count -gt 0) {
        $modelName = $modelsResp.data[0].id
    } elseif ($modelsResp.models -and $modelsResp.models.Count -gt 0) {
        $modelName = $modelsResp.models[0].name
    } else {
        $modelName = $DefaultModel
    }
} catch {
    $modelName = $DefaultModel
}

$modelId = ($modelName -replace '\.gguf$', '' -replace '[^a-zA-Z0-9]+', '-').ToLower().Trim('-')
if ([string]::IsNullOrWhiteSpace($modelId)) { $modelId = "qwen3-8-27b-q4-0" }
Write-Host "[INFO] Modello primario attivo sul server: $modelName ($modelId)" -ForegroundColor Green

# 4. Aggiornamento del file ~/.config/little-coder/models.json (senza UTF-8 BOM per compatibilita con Node.js)
if (!(Test-Path $ConfigDir)) {
    New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
}

$ctxWindow = 64000
if ($modelId -like "*27b*" -or $modelId -like "*qwen3-8*" -or $modelId -like "*qwen3.8*") {
    # Imposta finestra completa di 256k token per Qwen 3.8 27B
    $ctxWindow = 262144
} elseif ($modelId -like "*flash*" -or $modelId -like "*next*" -or $modelId -eq "qwen3.8-flash-next") {
    $ctxWindow = 131072
} elseif ($modelId -like "*spark*") {
    $ctxWindow = 1048576
}

$modelsConfig = @{
    default = "llamacpp/$modelId"
    providers = @{
        llamacpp = @{
            api = "openai-completions"
            baseUrl = $BaseUrl
            apiKey = "local"
            models = @(
                @{
                    id = $modelId
                    name = "$modelName (Tailscale GPU MI50)"
                    reasoning = $true
                    input = @("text")
                    contextWindow = $ctxWindow
                    maxTokens = 8192
                    cost = @{ input = 0; output = 0; cacheRead = 0; cacheWrite = 0 }
                }
            )
        }
    }
}

$jsonText = $modelsConfig | ConvertTo-Json -Depth 5
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($ConfigFile, $jsonText, $utf8NoBom)
Write-Host "[OK] Configurazione locale $ConfigFile aggiornata (Contesto: $ctxWindow token)." -ForegroundColor Gray

# 5. Configurazione variabili d'ambiente per il processo Little-Coder
$env:LLAMACPP_BASE_URL = $BaseUrl
$env:LLAMACPP_API_KEY = "local"
# Autocompattazione a ~85% del contesto delegando la sintesi a Qwen 3.5 2B su GPU (porta 8090)
$env:LITTLE_CODER_COMPACT_AT_PERCENT = "85"
$env:LITTLE_CODER_BASH_ALLOW = "git,gcc,g++,cc,make,cd,pwd,ls,find,which,python,python3,node,npm,npx,pip,pip3,pytest,javac,java,cargo,rustc,env,export,chmod,mkdir,cp,mv,rm,tar,curl,wget,head,tail,grep,egrep,fgrep,sed,cat,echo,awk,gawk,cut,sort,uniq,diff,cmp,tree,file,stat,jq,strings,tr,xargs,test,true,false,netstat,netstat.exe,powershell,powershell.exe,pwsh,pwsh.exe,taskkill,taskkill.exe,tasklist,tasklist.exe,nohup,sleep,pkill,kill,cmd,cmd.exe,mvn,mvn.cmd,./mvnw,gradle,./gradlew"

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  AVVIO SESSIONE INTERATTIVA LITTLE-CODER..." -ForegroundColor Green
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ""

# 6. Esecuzione di Little-Coder in modalita interattiva
node bin/little-coder.mjs --model "llamacpp/$modelId" --approve
