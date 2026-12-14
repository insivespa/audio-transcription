import importlib
import sys
import threading
import unittest
import wave
from unittest.mock import patch

from werkzeug.serving import make_server

import app

with patch.object(sys, 'argv', ['dictado_windows.py', '7863', '1', 'es', 'verbatim', '2', '75', 'clipboard']):
    dictation = importlib.import_module('dictado_windows')


class QueueIntegrationTests(unittest.TestCase):
    def test_recording_waits_for_busy_server_and_arrives_intact(self):
        server = make_server('127.0.0.1', 0, app.app, threaded=True)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        progress = []
        waiting = threading.Event()
        pcm = b'\x01\x00' * 160
        result = []
        failures = []

        def fake_worker(job_id, temp, source, *_args):
            outcome = {'state': 'error', 'error': 'No se pudo leer el audio'}
            try:
                with wave.open(str(source), 'rb') as audio:
                    valid = audio.getframerate() == 16000 and audio.readframes(160) == pcm
                outcome = {'state': 'done', 'text': 'Audio recibido'} if valid else {'state': 'error', 'error': 'Audio dañado'}
            finally:
                temp.cleanup()
                with app.jobs_lock:
                    app.lock.release()
                    app.jobs[job_id].update(outcome)

        def on_wait(value):
            progress.append(value)
            if value:
                waiting.set()

        def submit():
            try:
                result.append(dictation.submit_audio(pcm, 16000, on_wait=on_wait))
            except Exception as exc:  # noqa: BLE001 - Report any worker failure to the test thread.
                failures.append(exc)

        app.lock.acquire()
        try:
            with patch.object(app, 'PORT', server.server_port), patch.object(dictation, 'PORT', server.server_port), \
                 patch.object(app, 'run_transcription', side_effect=fake_worker):
                worker = threading.Thread(target=submit, daemon=True)
                worker.start()
                try:
                    self.assertTrue(waiting.wait(timeout=10), 'No se informó que el modelo estaba ocupado')
                finally:
                    app.lock.release()
                worker.join(timeout=15)
                self.assertFalse(worker.is_alive())
                self.assertFalse(failures, failures)
                self.assertEqual(result, ['Audio recibido'])
                self.assertEqual(progress, [True, False])
        finally:
            if app.lock.locked():
                app.lock.release()
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=5)
            app.jobs.clear()


if __name__ == '__main__':
    unittest.main()
