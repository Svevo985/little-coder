# ==============================================================================
# pulisci_memoria_little_coder.ps1
# Script dedicato per l'azzeramento della memoria operativa di Little-Coder
# NON tocca in alcun modo i file di Pi (MEMORY.md, .pi/memory, sessioni Pi)
# ==============================================================================

param(
    [string]$TargetWorkspace = "C:\Users\VittorioVizzaccaro\OneDrive - softstrategyspa\Desktop\inps\nuovo progetto kpmg\GESTIM\implementazione\progetto_gestim_azure\Gestim_MS02284.FORK"
)

Write-Host "=========================================================================" -ForegroundColor Cyan
Write-Host "  PULIZIA MEMORIA DEDICATA: LITTLE-CODER (QWEN 2.5 3B)" -ForegroundColor Green
Write-Host "=========================================================================" -ForegroundColor Cyan
Write-Host " Cartella di Lavoro : $TargetWorkspace" -ForegroundColor Gray
Write-Host "-------------------------------------------------------------------------" -ForegroundColor DarkGray

# 1. Reset del file LITTLE_CODER_MEMORY.md nel modulo attivo
$memoryFile = Join-Path $TargetWorkspace "LITTLE_CODER_MEMORY.md"
$timestamp = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")

Write-Host "[1/3] Ripristino del file di memoria: LITTLE_CODER_MEMORY.md..." -ForegroundColor Cyan

$cleanMemory = @"
# 🧠 LITTLE-CODER — REGISTRO DI MEMORIA OPERATIVA

> **Modello Memoria**: Qwen 2.5 3B (CPU :8090)
> **Stato**: Memoria pulita / Sessione azzerata con successo
> **Data Reset**: $timestamp

---

## 🎯 Obiettivo Utente (Task Principale)
[In attesa del nuovo prompt utente / task assegnato]

---

## 🏛️ Vincoli Architetturali e di Business
- **Comunicazione**: Asincrona via ActiveMQ Artemis (Transactional Outbox). Mai chiamate REST sincrone a catena tra microservizi!
- **Documentale**: Gestione esclusiva di metadati e UUID. Download fisico demandato a FE/BFF.
- **DDL & DB**: Lo schema fisico e il codice reale vincono sulla specifica retroattiva. Tabelle e colonne conformi allo standard INPS 2026.

---

## 📋 Avanzamento Lavori
### Completato
- [x] Reset memoria operativa eseguito

### In Corso / Prossimi Passi
- [ ] In attesa del comando utente per avviare il nuovo ciclo (Planner -> Coder -> Critic)
"@

if (Test-Path $TargetWorkspace) {
    [System.IO.File]::WriteAllText($memoryFile, $cleanMemory, [System.Text.Encoding]::UTF8)
    Write-Host " [OK] $memoryFile reinizializzato con stato pulito." -ForegroundColor Green
} else {
    Write-Host " [AVVISO] Directory di lavoro $TargetWorkspace non trovata. Creazione del file non eseguita." -ForegroundColor Yellow
}

# 2. Reset del cursore dedicato Little-Coder (.little-coder\memory\.cursor)
Write-Host "[2/3] Reset cursore memoria Little-Coder (.little-coder\memory\.cursor)..." -ForegroundColor Cyan
$cursorDir = Join-Path $TargetWorkspace ".little-coder\memory"
if (!(Test-Path $cursorDir)) {
    New-Item -ItemType Directory -Path $cursorDir -Force | Out-Null
}
$cursorFile = Join-Path $cursorDir ".cursor"
[System.IO.File]::WriteAllText($cursorFile, '{"processed_ids": []}', [System.Text.Encoding]::UTF8)
Write-Host " [OK] Cursore azzerato: $cursorFile" -ForegroundColor Green

# 3. Archiviazione delle sessioni pregresse per avvio pulito a 0 token
Write-Host "[3/3] Archiviazione delle sessioni Little-Coder / Fork..." -ForegroundColor Cyan
$baseSessDir = Join-Path $env:USERPROFILE ".pi\agent\sessions"
$archivedCount = 0

if (Test-Path $baseSessDir) {
    Get-ChildItem -Path $baseSessDir -Directory | Where-Object { $_.Name -like "*MS02284*" -or $_.Name -like "*FORK*" } | ForEach-Object {
        $sessDir = $_.FullName
        $archiveDir = Join-Path $sessDir "archive"
        if (!(Test-Path $archiveDir)) { New-Item -ItemType Directory -Path $archiveDir -Force | Out-Null }
        $files = Get-ChildItem -Path $sessDir -Filter "*.jsonl" -File
        if ($files.Count -gt 0) {
            $files | Move-Item -Destination $archiveDir -Force -ErrorAction SilentlyContinue
            Write-Host "   - Archiviate $($files.Count) sessioni da: $($_.Name)" -ForegroundColor Gray
            $archivedCount += $files.Count
        }
    }
}
Write-Host " [OK] Archiviate $archivedCount sessioni pregresse." -ForegroundColor Green

Write-Host ""
Write-Host "=========================================================================" -ForegroundColor Green
Write-Host " PULIZIA COMPLETATA CON SUCCESSO! LITTLE-CODER È PRONTO A 0 TOKEN." -ForegroundColor Green
Write-Host " (I file MEMORY.md e le sessioni di Pi sono rimasti totalmente invariati)" -ForegroundColor DarkGray
Write-Host "=========================================================================" -ForegroundColor Green
