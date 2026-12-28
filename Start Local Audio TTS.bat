@echo off
title Local Audio TTS
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "LOCAL_AUDIO_TTS_LAUNCHER=1"

rem An update replaces this file too. cmd reads a block in parentheses whole before running it, so
rem the blocks where that happens end by leaving, or by starting the new file from the top.
if exist ".update\ready.json" (
  echo  Updating... / Actualizando...
  ".update\base\Scripts\python.exe" app\update.py --apply && "%~f0" %*
)
if exist ".update\needs-installer" goto :install

".venv\Scripts\python.exe" -c "import neutts, soundfile" >nul 2>nul
if errorlevel 1 goto :install
if not exist "models\neutts-backbone-q8_0.gguf" goto :install
(
  ".venv\Scripts\python.exe" -u app\server.py --open %*
  if errorlevel 75 if not errorlevel 76 (
    set "LOCAL_AUDIO_TTS_UPDATED=1"
    "%~f0" %*
  )
  if errorlevel 1 pause
  exit /b
)

:install
set "LOCAL_AUDIO_TTS_UPDATED="
echo  Something is missing. Opening the installer...
echo  Falta algo. Abriendo el instalador...
call "%~dp0Install.bat"
