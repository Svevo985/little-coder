@echo off
chcp 65001 > nul
title Avvio Remoto Infrastruttura LLM (Ornith 35B + Spark 4B)
cd /d "%~dp0"

echo ======================================================================
echo  🚀 AVVIO REMOTO INFRASTRUTTURA LLM - GPU AMD INSTINCT MI50 (32GB)
echo ======================================================================
echo  Server Remoto : YOUR_TAILSCALE_IP (Tailscale)
echo  Modello 1     : Ornith 1.5 35B A3B (Porta 8085 - 254k Ctx)
echo  Modello 2     : Spark-X2.5-4B Q8    (Porta 8090 - 254k Ctx Memoria)
echo ======================================================================
echo.

python "controllo remoto\remote_llm_infra.py" start

echo.
pause
