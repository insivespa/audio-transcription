@echo off
setlocal
cd /d "%~dp0"
if not defined TRANSCRIPTION_PORT set "TRANSCRIPTION_PORT=7863"
if not exist ".venv\Scripts\python.exe" (
  echo No existe el entorno local. Inicia primero la aplicacion con iniciar.bat.
  pause
  exit /b 1
)
echo Reiniciando la aplicacion. Se interrumpira cualquier grabacion o transcripcion activa.
.venv\Scripts\python.exe reiniciar_servidor.py
if errorlevel 1 (
  pause
  exit /b 1
)
call iniciar.bat
