@echo off
title Local Audio TTS - Install / Instalar
cd /d "%~dp0"
if not exist "installer\window.ps1" (
  echo.
  echo  Extract the whole ZIP file first, then open Install.bat from the extracted folder.
  echo  Primero extrae todo el archivo ZIP y luego abre Install.bat desde la carpeta extraida.
  echo.
  pause
  exit /b 1
)
if /i "%~1"=="--console" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "installer\engine.ps1" %2 %3 %4 %5 %6 %7
  exit /b
)
start "" powershell -NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "installer\window.ps1"
