@echo off
rem AgentWorkbench desktop client is the Flutter shell (frontend\).
rem This launcher starts the packaged Flutter release build; the shell spawns
rem and supervises the Python backend (agent_workbench.api.server) itself.
setlocal
cd /d "%~dp0"
set "APP=frontend\build\windows\x64\runner\Release\agent_workbench_ui.exe"
if not exist "%APP%" (
  echo Flutter release build not found: %APP%
  echo Build it first: cd frontend ^&^& flutter build windows --release
  pause
  exit /b 1
)
start "" "%APP%"
endlocal
