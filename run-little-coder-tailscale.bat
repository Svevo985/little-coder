@echo off
rem ==============================================================================
rem Launcher per Little-Coder Client con inferenza remota via Tailscale
rem Avvia PowerShell bypassando la ExecutionPolicy locale e lanciando lo script ps1
rem ==============================================================================
title Little-Coder (Tailscale LLM)
cd /d "%~dp0"
powershell.exe -NoExit -ExecutionPolicy Bypass -File "%~dp0run-little-coder-tailscale.ps1"