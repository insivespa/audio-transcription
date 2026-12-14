"""Optional global dictation helper for the locally running Windows application."""
import ctypes
import io
import json
import logging
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
import uuid
import wave
from ctypes import wintypes

import psutil
import pyperclip
import sounddevice as sd
import uiautomation as auto

PORT, PARENT_PID, LANGUAGE, MODE = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
MODIFIERS, TRIGGER_VK, ACTION = int(sys.argv[5]), int(sys.argv[6]), sys.argv[7]
user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetParent.argtypes = (wintypes.HWND,)
user32.GetParent.restype = wintypes.HWND
logger = logging.getLogger(__name__)
DOUBLE_PRESS_SECONDS = 0.8
MAX_AUDIO_BYTES = 400 * 1024 * 1024


class KeyboardEvent(ctypes.Structure):
    _fields_ = [('vkCode', wintypes.DWORD), ('scanCode', wintypes.DWORD),
                ('flags', wintypes.DWORD), ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
user32.SetWindowsHookExW.restype = wintypes.HANDLE
user32.CallNextHookEx.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = (wintypes.HANDLE,)


class DoublePressDetector:
    def __init__(self):
        self.last = 0.0
        self.holding_k = False

    def on_down(self, matches, now, recording=False):
        if self.holding_k:
            return True, False
        if not matches:
            return False, False
        self.holding_k = True
        double = recording or 0 < now - self.last <= DOUBLE_PRESS_SECONDS
        self.last = 0 if double else now
        return True, double

    def on_up(self):
        if not self.holding_k:
            return False
        self.holding_k = False
        return True


def focused_editable():
    """Return a stable identity, only for a writable, non-password focused field."""
    try:
        with auto.UIAutomationInitializerInThread():
            hwnd = int(user32.GetForegroundWindow() or 0)
            control = auto.GetFocusedControl()
            if not hwnd or control is None or not control.IsEnabled or control.IsPassword or not control.HasKeyboardFocus:
                return None
            if control.ControlTypeName not in {"EditControl", "DocumentControl", "ComboBoxControl"}:
                return None
            value = control.GetPattern(auto.PatternId.ValuePattern)
            if value is None or value.IsReadOnly:
                return None
            runtime_id = tuple(control.GetRuntimeId() or ())
            return (hwnd, runtime_id) if runtime_id else None
    except Exception:  # noqa: BLE001 - Accessibility providers can fail in different ways; never paste on failure.
        # Some apps do not expose accessibility information. Copy only in that case.
        return None


def press_paste():
    # Do not synthesize a shortcut while the user is holding a modifier.
    if any(user32.GetAsyncKeyState(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        return False
    auto.SendKeys('{Ctrl}v', interval=0.01, waitTime=0)
    return True


def shortcut_name():
    parts = []
    if MODIFIERS & 2:
        parts.append('Ctrl')
    if MODIFIERS & 1:
        parts.append('Alt')
    if MODIFIERS & 4:
        parts.append('Shift')
    parts.append('Espacio' if TRIGGER_VK == 32 else f'F{TRIGGER_VK - 111}' if TRIGGER_VK >= 112 else chr(TRIGGER_VK))
    return ' + '.join(parts)


def submit_audio(pcm, rate, on_wait=None):
    wav = io.BytesIO()
    with wave.open(wav, 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(pcm)
    boundary = 'dictado' + uuid.uuid4().hex
    fields = {'language': LANGUAGE, 'mode': MODE}
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.extend([
        f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="dictado.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode(),
        wav.getvalue(), f'\r\n--{boundary}--\r\n'.encode(),
    ])
    request = urllib.request.Request(
        f'http://127.0.0.1:{PORT}/transcribir', b''.join(parts),
        {'Content-Type': f'multipart/form-data; boundary={boundary}'}, method='POST',
    )
    try:
        while True:
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    job_id = json.load(response)['job_id']
                break
            except urllib.error.HTTPError as error:
                if error.code != 409:
                    raise
                error.close()
                if on_wait:
                    on_wait(True)
                while True:
                    time.sleep(1)
                    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/estado-procesamiento', timeout=30) as response:
                        if not json.load(response)['busy']:
                            break
                if on_wait:
                    on_wait(False)
        while True:
            time.sleep(0.5)
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/transcripciones/{job_id}', timeout=30) as response:
                result = json.load(response)
            if result['state'] == 'done':
                return result['text'].strip()
            if result['state'] == 'error':
                raise RuntimeError(result.get('error', 'No se pudo transcribir.'))
    except urllib.error.HTTPError as error:
        try:
            message = json.loads(error.read().decode('utf-8')).get('error')
        except (AttributeError, OSError, UnicodeError, ValueError):
            message = None
        raise RuntimeError(message or 'No se pudo conectar con la aplicación local.') from error


class DictationOverlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        self.background = '#173c32'
        self.width = min(420, max(220, self.root.winfo_screenwidth() - 32))
        self.root.configure(bg=self.background)
        self.root.geometry(f'{self.width}x100+0+0')
        self.frame = tk.Frame(self.root, bg=self.background, padx=18, pady=14)
        self.frame.pack(fill='both', expand=True)
        heading = tk.Frame(self.frame, bg=self.background)
        heading.pack(fill='x', pady=(0, 6))
        tk.Label(heading, text='●', bg=self.background, fg='#6be0aa', font=('Segoe UI', 10)).pack(side='left', padx=(0, 7))
        tk.Label(heading, text='DICTADO LOCAL', bg=self.background, fg='#b9dbcc', font=('Segoe UI', 9, 'bold')).pack(side='left')
        self.label = tk.Label(self.frame, text='', anchor='w', justify='left', bg=self.background, fg='white', font=('Segoe UI', 10), wraplength=self.width - 42)
        self.label.pack(fill='x')
        self.button = tk.Button(self.frame, text='Detener y transcribir', command=self.stop_recording, relief='flat', bg='#d8eee4', activebackground='#c5e7d8', fg='#173c32', font=('Segoe UI', 9, 'bold'), padx=12, pady=4, cursor='hand2')
        self.button.pack(anchor='w', pady=(10, 0))
        self.root.update_idletasks()
        # A no-activate tool window does not steal focus from the target text field.
        self.hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)
        style = user32.GetWindowLongW(self.hwnd, -20)
        user32.SetWindowLongW(self.hwnd, -20, style | 0x08000000 | 0x00000080)
        self.state = 'idle'
        self.events: queue.Queue[tuple[str, str | None]] = queue.Queue()
        self.frames = []
        self.frame_bytes = 0
        self.record_error = None
        self.stream = None
        self.focus = None
        self.started = 0.0
        self.hide_at = None
        self.next_parent_check = 0.0
        self.pending_text = None
        self.parent_process = psutil.Process(PARENT_PID)
        self.root.after(100, self.tick)

    def fit_window(self):
        """Fit the complete status text and button, then round the Windows window region."""
        self.root.update_idletasks()
        height = self.frame.winfo_reqheight()
        x = max(0, (self.root.winfo_screenwidth() - self.width) // 2)
        y = max(0, self.root.winfo_screenheight() - height - 76)
        self.root.geometry(f'{self.width}x{height}+{x}+{y}')
        self.root.update_idletasks()
        rect = wintypes.RECT()
        if user32.GetWindowRect(self.hwnd, ctypes.byref(rect)):
            width_px, height_px = rect.right - rect.left, rect.bottom - rect.top
            gdi32 = ctypes.windll.gdi32
            gdi32.CreateRoundRectRgn.argtypes = (ctypes.c_int,) * 6
            gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
            user32.SetWindowRgn.argtypes = (wintypes.HWND, wintypes.HANDLE, wintypes.BOOL)
            radius = max(16, round(22 * width_px / self.width))
            region = gdi32.CreateRoundRectRgn(0, 0, width_px + 1, height_px + 1, radius, radius)
            if region and not user32.SetWindowRgn(self.hwnd, region, True):
                gdi32.DeleteObject(region)

    def show(self, text, button=False, hide_after=None):
        self.label.config(text=text)
        if button:
            self.button.pack(anchor='w', pady=(10, 0))
        else:
            self.button.pack_forget()
        self.hide_at = time.monotonic() + hide_after if hide_after else None
        self.root.deiconify()
        self.root.attributes('-topmost', True)
        self.fit_window()

    def toggle(self):
        if self.state == 'idle':
            self.start_recording()
        elif self.state == 'recording':
            self.stop_recording()
        else:
            self.show('Transcribiendo… Espera a que termine.')

    def start_recording(self):
        if self.pending_text is not None:
            self.show('Hay un texto pendiente. Pulsa Reintentar copiar antes de grabar nuevamente.', button=True)
            return
        self.button.config(text='Detener y transcribir', command=self.stop_recording)
        self.focus = focused_editable() if ACTION == 'paste' else None
        self.frames, self.frame_bytes, self.record_error = [], 0, None
        try:
            info = sd.query_devices(kind='input')
            self.rate = int(info['default_samplerate'])
            self.stream = sd.RawInputStream(samplerate=self.rate, channels=1, dtype='int16', callback=self.capture)
            self.stream.start()
            self.state = 'recording'
            self.started = time.monotonic()
            self.show(f'Grabando 00:00 · {shortcut_name()} para detener', button=True)
        except Exception:  # noqa: BLE001 - Device and GUI failures must leave recording disabled.
            if self.stream is not None:
                try:
                    self.stream.close()
                except Exception:  # noqa: BLE001 - Best-effort device cleanup after startup failure.
                    logger.warning('No se pudo cerrar el micrófono después del error de inicio.')
                self.stream = None
            self.state = 'idle'
            self.show('No se pudo abrir el micrófono. Revisa su conexión y permisos.', hide_after=7)

    def capture(self, indata, _frames, _time_info, status):
        if status.input_overflow:
            self.record_error = 'Se perdió parte del audio; intenta grabar de nuevo.'
        chunk = bytes(indata)
        if self.frame_bytes + len(chunk) > MAX_AUDIO_BYTES:
            self.record_error = 'La grabación alcanzó el tamaño máximo.'
            self.events.put(('stop', None))
        else:
            self.frames.append(chunk)
            self.frame_bytes += len(chunk)

    def stop_recording(self):
        if self.state != 'recording':
            return
        self.state = 'processing'
        stream, self.stream = self.stream, None
        try:
            if stream is not None:
                stream.stop()
        except Exception:  # noqa: BLE001 - Always attempt to close the device even after an unknown driver error.
            self.record_error = 'No se pudo finalizar la grabación. Revisa el micrófono e inténtalo nuevamente.'
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:  # noqa: BLE001 - Report failure to release the audio device.
                    self.record_error = 'No se pudo cerrar el micrófono. Revisa el dispositivo e inténtalo nuevamente.'
        try:
            pcm = b''.join(self.frames)
        except MemoryError:
            pcm = b''
            self.record_error = 'La grabación es demasiado larga para la memoria disponible.'
        finally:
            self.frames = []
        if self.record_error or not pcm:
            self.state = 'idle'
            self.show(self.record_error or 'No se detectó audio.', hide_after=7)
            return
        self.show('Transcribiendo audio en tu computador…')
        threading.Thread(target=self.transcribe, args=(pcm,), daemon=True).start()

    def transcribe(self, pcm):
        try:
            text = submit_audio(pcm, self.rate, on_wait=lambda waiting: self.events.put(('waiting', '1' if waiting else '0')))
            self.events.put(('result', text))
        except Exception as error:  # noqa: BLE001 - Surface background worker failures to the indicator.
            self.events.put(('error', str(error)))

    def complete(self, text):
        if not text:
            self.state = 'idle'
            self.show('No se detectó voz en la grabación.', hide_after=5)
            return
        try:
            pyperclip.copy(text)
        except Exception:  # noqa: BLE001 - Keep the result available for retry on clipboard failures.
            self.pending_text = text
            self.state = 'idle'
            self.button.config(text='Reintentar copiar', command=self.retry_copy)
            self.show('No se pudo copiar al portapapeles. Puedes reintentarlo.', button=True)
            return
        self.pending_text = None
        self.button.config(text='Detener y transcribir', command=self.stop_recording)
        # Paste only into the very same confirmed writable field, if it remains focused.
        try:
            pasted = ACTION == 'paste' and self.focus is not None and self.focus == focused_editable() and press_paste()
        except Exception:  # noqa: BLE001 - Never lose the copied result if simulated paste fails.
            pasted = False
        self.state = 'idle'
        self.show('Texto copiado y pegado.' if pasted else 'Texto copiado. Pégalo donde quieras con Ctrl + V.', hide_after=4)

    def retry_copy(self):
        if self.pending_text is not None:
            self.complete(self.pending_text)

    def tick(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == 'toggle':
                    self.toggle()
                elif kind == 'stop':
                    self.stop_recording()
                elif kind == 'result':
                    self.complete(data or '')
                elif kind == 'error':
                    self.state = 'idle'
                    self.show('No se pudo transcribir: ' + (data or 'Error desconocido.'), hide_after=8)
                elif kind == 'waiting':
                    self.show('Esperando a que termine otra transcripción…' if data == '1' else 'Transcribiendo audio en tu computador…')
        except queue.Empty:
            pass
        if self.state == 'recording':
            elapsed = int(time.monotonic() - self.started)
            self.label.config(text=f'Grabando {elapsed // 60:02}:{elapsed % 60:02} · {shortcut_name()} para detener')
            self.root.update_idletasks()
            if self.frame.winfo_reqheight() != self.root.winfo_height():
                self.fit_window()
        if self.hide_at and time.monotonic() >= self.hide_at:
            self.root.withdraw()
            self.hide_at = None
        # Exit when the parent application closes; never leave the microphone active.
        if time.monotonic() >= self.next_parent_check:
            self.next_parent_check = time.monotonic() + 2
            try:
                parent_running = self.parent_process.is_running()
            except (psutil.Error, OSError):
                parent_running = False
            if not parent_running:
                stream, self.stream = self.stream, None
                if stream is not None:
                    for action in (stream.stop, stream.close):
                        try:
                            action()
                        except Exception:  # noqa: BLE001 - Attempt both stop and close independently.
                            logger.warning('No se pudo completar el cierre del micrófono.')
                self.root.destroy()
                return
        self.root.after(100, self.tick)


def register_hotkey(events, ready, state):
    detector = DoublePressDetector()

    @HOOKPROC
    def keyboard_hook(code, message, data):
        if code >= 0:
            key = ctypes.cast(data, ctypes.POINTER(KeyboardEvent)).contents
            # Inspect only the shortcut key and never record or store other keys.
            if key.vkCode == TRIGGER_VK and not (key.flags & 0x10):
                if message in (0x0100, 0x0104):
                    pressed = (2 if user32.GetAsyncKeyState(0x11) & 0x8000 else 0) | (1 if user32.GetAsyncKeyState(0x12) & 0x8000 else 0) | (4 if user32.GetAsyncKeyState(0x10) & 0x8000 else 0)
                    windows_key = any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x5B, 0x5C))
                    consumed, double = detector.on_down(pressed == MODIFIERS and not windows_key, time.monotonic(), state() == 'recording')
                    if double:
                        events.put(('toggle', None))
                    if consumed:
                        return 1
                elif message in (0x0101, 0x0105) and detector.on_up():
                    return 1
        return user32.CallNextHookEx(None, code, message, data)

    hook = user32.SetWindowsHookExW(13, keyboard_hook, None, 0)
    if not hook:
        ready.put(False)
        return
    ready.put(True)
    msg = wintypes.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        user32.UnhookWindowsHookEx(hook)


def main():
    try:
        overlay = DictationOverlay()
        ready: queue.Queue[bool] = queue.Queue(maxsize=1)
        threading.Thread(target=register_hotkey, args=(overlay.events, ready, lambda: overlay.state), daemon=True).start()
        if not ready.get(timeout=5):
            print(json.dumps({'ready': False, 'error': 'Windows no permitió activar la escucha del atajo.'}), flush=True)
            return
        print(json.dumps({'ready': True}), flush=True)
        overlay.root.mainloop()
    except Exception:  # noqa: BLE001 - The launcher must always receive a startup failure response.
        print(json.dumps({'ready': False, 'error': 'No se pudo iniciar el indicador flotante.'}), flush=True)


if __name__ == '__main__':
    main()
