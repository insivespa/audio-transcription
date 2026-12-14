import os
import unittest
from contextlib import suppress

import psutil

import app


@unittest.skipUnless(os.name == 'nt' and os.environ.get('HOTKEY_TESTS') == '1',
                     'Define HOTKEY_TESTS=1 para probar el atajo de Windows')
class WindowsHelperTests(unittest.TestCase):
    def test_enable_disable_releases_helper_processes(self):
        client = app.app.test_client()
        base_url = f'http://127.0.0.1:{app.PORT}'
        response = client.post('/dictado/activar', base_url=base_url,
                               json={'language': 'es', 'modifiers': 6, 'key': 123, 'action': 'clipboard'})
        self.assertEqual(response.status_code, 200, response.json)
        process = app.dictation_process
        self.assertIsNotNone(process)
        children = psutil.Process(process.pid).children(recursive=True)
        try:
            self.assertTrue(process.stdout.closed, 'La tubería de inicio quedó abierta innecesariamente')
            response = client.post('/dictado/desactivar', base_url=base_url, json={})
            self.assertEqual(response.status_code, 200, response.json)
            _, alive = psutil.wait_procs(children, timeout=5)
            self.assertEqual(alive, [], 'El proceso de dictado siguió activo tras deshabilitarlo')
            self.assertFalse(client.get('/dictado/estado', base_url=base_url).json['active'])
        finally:
            for child in children:
                with suppress(psutil.Error):
                    if child.is_running():
                        child.terminate()
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
