@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo  PCC ESS Agent - starting server...
echo  Will open http://localhost:80 once ready...
echo.

:: Kill any old process on port 80
for /F "tokens=5" %%P in ('netstat -ano 2^>nul ^| findstr ":80 "') do (
    taskkill /PID %%P /F >nul 2>&1
)

:: Open a new minimized cmd window; /D sets working dir so api.app is found
start "ESS Agent Server" /D "%~dp0" /MIN cmd /K ".venv\Scripts\python.exe -m uvicorn api.app:app --host 0.0.0.0 --port 80"

:: Health-check loop: poll up to 20 s
set READY=0
for /L %%i in (1,1,20) do (
    if !READY!==0 (
        timeout /T 1 /NOBREAK >nul
        curl.exe -s -o nul -w "%%{http_code}" http://localhost:80/api/health > %TEMP%\ess_hc.txt 2>nul
        set /P HC=< %TEMP%\ess_hc.txt
        if "!HC!"=="200" set READY=1
    )
)

if "!READY!"=="1" (
    echo  Server is up - opening browser...
    start http://localhost:80
    echo.
    echo  ESS Agent is running in the "ESS Agent Server" window ^(minimised^).
    echo  To stop: close that window or press Ctrl+C in it.
) else (
    powershell -NoProfile -Command "Add-Type -AssemblyName PresentationCore,PresentationFramework; [System.Windows.MessageBox]::Show('PCC ESS Agent failed to start.`n`nPlease check:`n  1. Neo4j is Running in Neo4j Desktop`n  2. No other app using port 80', 'Startup Error', 'OK', 'Error')" >nul 2>&1
    echo  Startup failed. Make sure Neo4j is running first.
)
