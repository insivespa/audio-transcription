@echo off
setlocal
cd /d "%~dp0"
set "UV_CACHE_DIR=%CD%\.uv-cache"
set "HF_HOME=%CD%\.hf-cache"
if not defined TRANSCRIPTION_PORT set "TRANSCRIPTION_PORT=7863"
powershell -NoProfile -Command "try { if ((Invoke-RestMethod -Uri 'http://127.0.0.1:%TRANSCRIPTION_PORT%/version-aplicacion' -TimeoutSec 2).global_dictation -eq $true) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  echo La aplicacion ya esta abierta en http://127.0.0.1:%TRANSCRIPTION_PORT%.
  start "" "http://127.0.0.1:%TRANSCRIPTION_PORT%/"
  exit /b 0
)
where uv >nul 2>nul
if errorlevel 1 (
  echo No se encontro uv. Instalalo desde https://docs.astral.sh/uv/getting-started/installation/
  pause
  exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo No se encontro FFmpeg. Instalalo y agregalo al PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Preparando Python y entorno local...
  uv venv --python 3.11 .venv
  if errorlevel 1 goto error
)
if not exist ".venv\.dependencias-listas-v3" (
  echo Instalando dependencias...
  uv pip install --python .venv\Scripts\python.exe -r requirements.txt
  if errorlevel 1 goto error
  echo ok>".venv\.dependencias-listas-v3"
)
echo.
echo Abre http://127.0.0.1:%TRANSCRIPTION_PORT% en tu navegador.
echo La primera transcripcion descargara el modelo; puede tardar varios minutos.
echo Para detener la aplicacion, cierra esta ventana o pulsa Ctrl+C.
.venv\Scripts\python.exe app.py
if errorlevel 1 goto error
exit /b 0
:error
echo.
echo No se pudo iniciar. Revisa el mensaje de error anterior.
pause
exit /b 1
