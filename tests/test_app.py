import io
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import torch
from werkzeug.datastructures import FileStorage

import app


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        self.base_url = f'http://127.0.0.1:{app.PORT}'
        app.jobs.clear()
        self.assertFalse(app.lock.locked())

    def tearDown(self):
        if app.lock.locked():
            app.lock.release()
        app.jobs.clear()

    def test_cleanup_failure_does_not_leave_job_lock_held(self):
        temp = SimpleNamespace(name='unused', cleanup=lambda: (_ for _ in ()).throw(OSError('cleanup failed')))
        with patch.object(app.tempfile, 'TemporaryDirectory', return_value=temp), \
             patch.object(FileStorage, 'save', side_effect=OSError('save failed')):
            response = self.client.post('/transcribir', base_url=self.base_url,
                                        data={'audio': (io.BytesIO(b'audio'), 'sample.wav')})
        self.assertEqual(response.status_code, 500)
        self.assertFalse(app.lock.locked())

    def test_completed_job_is_not_visible_until_lock_is_released(self):
        cleanup_started, finish_cleanup = threading.Event(), threading.Event()
        class BlockedTemp:
            name = 'unused'
            def cleanup(self):
                cleanup_started.set()
                finish_cleanup.wait(timeout=20)

        class Processor:
            feature_extractor = SimpleNamespace(max_audio_clip_s=35)
            tokenizer = SimpleNamespace(pad_token_id=0)
            def apply_transcription_request(self, *args, **kwargs):
                return {'audio_chunk_index': [(0, None)]}
            def decode(self, *args, **kwargs):
                return ['Texto de prueba']

        model = SimpleNamespace(device=SimpleNamespace(type='cpu'))
        options = {'device': 'cpu', 'chunk_seconds': 35, 'timestamps': False}
        job_id = 'test'
        app.jobs[job_id] = {'state': 'preparing'}
        app.lock.acquire()
        with patch.object(app, 'model', model), patch.object(app, 'processor', Processor()), \
             patch.object(app.subprocess, 'run', return_value=SimpleNamespace(returncode=0)), \
             patch.object(np, 'fromfile', return_value=np.ones(1000, dtype=np.float32)), \
             patch.object(app, 'generate_in_chunks', return_value=([torch.tensor([1, 2])], [], [])):
            worker = threading.Thread(target=app.run_transcription, args=(job_id, BlockedTemp(), 'input', 'es', 'verbatim', options))
            worker.start()
            try:
                self.assertTrue(cleanup_started.wait(timeout=30), 'El trabajo no llegó a la limpieza')
                self.assertNotEqual(app.jobs[job_id]['state'], 'done')
                self.assertTrue(app.lock.locked())
            finally:
                finish_cleanup.set()
                worker.join(timeout=30)
            self.assertFalse(worker.is_alive())
            self.assertEqual(app.jobs[job_id]['state'], 'done')
            self.assertFalse(app.lock.locked())

    def test_dictation_action_must_be_a_string(self):
        response = self.client.post('/dictado/activar', base_url=self.base_url,
                                    json={'language': 'es', 'action': []})
        self.assertEqual(response.status_code, 400)

    def test_processing_status_reflects_job_lock(self):
        response = self.client.get('/estado-procesamiento', base_url=self.base_url)
        self.assertFalse(response.json['busy'])
        app.lock.acquire()
        response = self.client.get('/estado-procesamiento', base_url=self.base_url)
        self.assertTrue(response.json['busy'])
        app.lock.release()

    def test_cross_origin_requests_are_rejected(self):
        response = self.client.get('/estado-procesamiento', base_url=self.base_url,
                                   headers={'Origin': 'https://example.com'})
        self.assertEqual(response.status_code, 403)

    def test_dictation_requires_a_json_object(self):
        for payload in ([], None, 'text'):
            response = self.client.post('/dictado/activar', base_url=self.base_url,
                                        data=json.dumps(payload), content_type='application/json')
            self.assertEqual(response.status_code, 400, payload)

    def test_failed_job_is_not_visible_until_lock_is_released(self):
        cleanup_started, finish_cleanup = threading.Event(), threading.Event()
        class BlockedTemp:
            name = 'unused'
            def cleanup(self):
                cleanup_started.set()
                finish_cleanup.wait(timeout=20)

        job_id = 'failure'
        app.jobs[job_id] = {'state': 'preparing'}
        app.lock.acquire()
        with patch.object(app.subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
            worker = threading.Thread(target=app.run_transcription, args=(job_id, BlockedTemp(), 'input', 'es', 'verbatim', {}))
            worker.start()
            try:
                self.assertTrue(cleanup_started.wait(timeout=30))
                self.assertNotEqual(app.jobs[job_id]['state'], 'error')
                self.assertTrue(app.lock.locked())
            finally:
                finish_cleanup.set()
                worker.join(timeout=30)
            self.assertEqual(app.jobs[job_id]['state'], 'error')
            self.assertFalse(app.lock.locked())


if __name__ == '__main__':
    unittest.main()
