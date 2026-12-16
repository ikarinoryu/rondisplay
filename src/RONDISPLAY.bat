@echo off
rem RONDISPLAY launcher. Starts the local helper (needs admin for USB) and opens the page.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%system\python\pythonw.exe"
set "APP=%HERE%system\app\server.py"
set "URL=http://127.0.0.1:8765/"

powershell -NoProfile -Command "try{Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 '%URL%api/ping' | Out-Null; exit 0}catch{exit 1}"
if %errorlevel%==0 goto open

powershell -NoProfile -Command "Start-Process -FilePath '%PY%' -ArgumentList '\"%APP%\"' -WorkingDirectory '%HERE%system' -Verb RunAs"
if errorlevel 1 (
  echo Beambox USB needs administrator permission to talk to the badge.
  pause
  exit /b 1
)
powershell -NoProfile -Command "for($i=0;$i -lt 40;$i++){try{Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 '%URL%api/ping' | Out-Null; exit 0}catch{Start-Sleep -Milliseconds 300}}; exit 1"

:open
start "" "%URL%"
