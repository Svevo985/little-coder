@echo off
rem Launcher Windows per Little-Coder con supporto Node 22.19+
if exist "%LOCALAPPDATA%\NodeJS\node.exe" (
    set "PATH=%LOCALAPPDATA%\NodeJS;%PATH%"
)
node "%~dp0bin\little-coder.mjs" %*
