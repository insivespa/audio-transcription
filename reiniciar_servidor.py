"""Stop only this project's local server before a user-requested restart."""
import os
import sys
from pathlib import Path

import psutil

root = Path(__file__).resolve().parent
port = int(os.environ.get('TRANSCRIPTION_PORT', '7863'))
try:
    connections = [c for c in psutil.net_connections(kind='tcp')
                   if c.status == psutil.CONN_LISTEN and c.laddr.port == port]
except (psutil.Error, OSError) as exc:
    print(f'No se pudo comprobar el puerto con seguridad: {exc}')
    sys.exit(1)
if not connections:
    print('No hay un servidor activo en el puerto indicado.')
    sys.exit(0)

pids = {c.pid for c in connections}
if None in pids or len(pids) != 1:
    print('No se puede identificar con seguridad el servidor. No se detuvo ningún proceso.')
    sys.exit(1)

try:
    process = psutil.Process(pids.pop())
    command = process.cmdline()
    cwd = Path(process.cwd()).resolve()
    is_project = (process.name().lower() in {'python.exe', 'pythonw.exe'} and cwd == root
                  and any((cwd / arg).resolve() == root / 'app.py' for arg in command[1:] if not arg.startswith('-')))
    if not is_project:
        print('El puerto está ocupado por otro programa. No se detuvo ningún proceso.')
        sys.exit(1)
    helpers = []
    for child in process.children(recursive=True):
        try:
            args = child.cmdline()
            if Path(child.cwd()).resolve() == root and any(
                (root / arg).resolve() == root / 'dictado_windows.py' for arg in args[1:] if not arg.startswith('-')
            ):
                helpers.append(child)
        except (psutil.Error, OSError):
            continue
    process.terminate()
    process.wait(timeout=10)
    _, active_helpers = psutil.wait_procs(helpers, timeout=5)
    if active_helpers:
        print('El proceso anterior de dictado no se cerró. Espera unos segundos e inténtalo nuevamente.')
        sys.exit(1)
    print('Servidor anterior detenido. El atajo global se desactivará al cerrarse el proceso.')
except (psutil.Error, OSError) as exc:
    print(f'No se pudo detener el servidor con seguridad: {exc}')
    sys.exit(1)
