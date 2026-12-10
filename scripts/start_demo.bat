@echo off
setlocal
cd /d "%~dp0\.."

set "BASEX_PORT=1984"
set "BASEX_INSTALL_DIR=C:\basex"
if exist ".env" for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
  if "%%A"=="BASEX_PORT" set "BASEX_PORT=%%B"
  if "%%A"=="BASEX_INSTALL_DIR" set "BASEX_INSTALL_DIR=%%B"
)

where java >nul 2>nul || (echo ❌ Java 17+ est introuvable. Installe Java, puis relance ce fichier.& exit /b 1)
if not exist "%BASEX_INSTALL_DIR%\bin\basexserver.bat" set "BASEX_INSTALL_DIR=C:\basex"
if not exist "%BASEX_INSTALL_DIR%\bin\basexserver.bat" (echo ❌ BaseX est introuvable. Configure BASEX_INSTALL_DIR dans .env.& exit /b 1)
if not exist ".venv\bin\python.exe" if not exist ".venv\Scripts\python.exe" (echo ❌ Environnement Python .venv introuvable. Crée-le et installe requirements.txt.& exit /b 1)
if exist ".venv\bin\python.exe" (set "PYTHON=.venv\bin\python.exe") else (set "PYTHON=.venv\Scripts\python.exe")

set "BASEX_JVM=-Dorg.basex.path=%CD%\data\basex-instance"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=Get-NetTCPConnection -State Listen -LocalPort %BASEX_PORT% -ErrorAction SilentlyContinue; if(-not $p){Start-Process -WindowStyle Hidden -FilePath '%BASEX_INSTALL_DIR%\bin\basexserver.bat' -ArgumentList '-p%BASEX_PORT%' -WorkingDirectory '%CD%'}"
if errorlevel 1 (echo ❌ Impossible de lancer BaseX.& exit /b 1)

set "BASEX_READY="
for /l %%i in (1,1,20) do (
  powershell -NoProfile -Command "if(Test-NetConnection 127.0.0.1 -Port %BASEX_PORT% -InformationLevel Quiet){exit 0}else{exit 1}" >nul 2>nul && set "BASEX_READY=1" && goto :basex_ok
  timeout /t 1 /nobreak >nul
)
:basex_ok
if not defined BASEX_READY (echo ❌ BaseX ne répond pas. Vérifie le mot de passe et le port 1984.& exit /b 1)
echo ✅ Java et BaseX répondent.
"%PYTHON%" scripts\test_basex.py || exit /b 1
echo Démarrage d'OliveConnect...
"%PYTHON%" -m backend.server
