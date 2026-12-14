import io
import os
import time
import unittest

import numpy as np
import soundfile as sf

import app


@unittest.skipUnless(os.environ.get('ASR_TEST_AUDIO'), 'Define ASR_TEST_AUDIO para probar el modelo real')
class ModelIntegrationTests(unittest.TestCase):
    def test_long_audio_with_word_timestamps(self):
        samples, rate = sf.read(os.environ['ASR_TEST_AUDIO'], dtype='float32')
        self.assertEqual(rate, 16000)
        audio = io.BytesIO()
        sf.write(audio, np.tile(samples, 4), rate, format='WAV')
        audio.seek(0)
        client = app.app.test_client()
        base_url = f'http://127.0.0.1:{app.PORT}'
        response = client.post('/transcribir', base_url=base_url, data={
            'audio': (audio, 'sample.wav'), 'language': 'es', 'device': 'cpu',
            'chunk_seconds': '20', 'timestamps': 'true',
        })
        self.assertEqual(response.status_code, 202, response.json)
        job_id = response.json['job_id']
        deadline = time.monotonic() + 180
        progress = []
        while time.monotonic() < deadline:
            result = client.get('/transcripciones/' + job_id, base_url=base_url).json
            if result.get('state') == 'processing' and result.get('chunks_total'):
                progress.append(result['progress'])
            if result['state'] in {'done', 'error'}:
                break
            time.sleep(0.1)
        self.assertEqual(result['state'], 'done', result.get('error'))
        self.assertIn('sentido', result['text'].lower())
        self.assertGreater(len(result['timestamps']), 5)
        self.assertTrue(any(0 < percent < 100 for percent in progress), progress)
        self.assertFalse(app.lock.locked())


if __name__ == '__main__':
    unittest.main()
