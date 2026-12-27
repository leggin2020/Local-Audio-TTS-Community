@echo off
title Local Audio TTS
cd /d "%~dp0"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -c "import neutts, soundfile" >nul 2>nul
if errorlevel 1 goto :install
if not exist "models\neutts-backbone-q8_0.gguf" goto :install
".venv\Scripts\python.exe" -u app\server.py --open %*
if errorlevel 1 pause
exit /b

:install
echo  Something is missing. Opening the installer...
echo  Falta algo. Abriendo el instalador...
call "%~dp0Install.bat"
