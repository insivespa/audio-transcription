import importlib
import io
import json
import queue
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

with patch.object(sys, 'argv', ['dictado_windows.py', '7863', '1', 'es', 'verbatim', '2', '75', 'paste']):
    dictation = importlib.import_module('dictado_windows')


class DictationTests(unittest.TestCase):
    def test_double_press_starts_and_third_stops(self):
        detector = dictation.DoublePressDetector()
        self.assertEqual(detector.on_down(True, 10.0), (True, False))
        self.assertEqual(detector.on_down(True, 10.1), (True, False))  # key repeat
        self.assertTrue(detector.on_up())
        self.assertEqual(detector.on_down(True, 10.4), (True, True))
        self.assertTrue(detector.on_up())
        self.assertEqual(detector.on_down(True, 12.0, recording=True), (True, True))
        self.assertTrue(detector.on_up())
        self.assertEqual(detector.on_down(True, 13.0), (True, False))
        self.assertTrue(detector.on_up())
        self.assertEqual(detector.on_down(True, 14.0), (True, False))

    def test_busy_model_waits_and_retries_without_losing_audio(self):
        def response(data):
            return io.BytesIO(json.dumps(data).encode())
        conflict = HTTPError('http://127.0.0.1/transcribir', 409, 'busy', {}, io.BytesIO(b'{}'))
        replies = [conflict, response({'busy': True}), response({'busy': False}),
                   response({'job_id': 'job'}), response({'state': 'done', 'text': 'Texto'})]
        progress = []
        with patch.object(dictation.urllib.request, 'urlopen', side_effect=replies) as urlopen, \
             patch.object(dictation.time, 'sleep'):
            result = dictation.submit_audio(b'\0\0' * 160, 16000, on_wait=progress.append)
        self.assertEqual(result, 'Texto')
        self.assertEqual(progress, [True, False])
        self.assertEqual(urlopen.call_count, 5)

    def test_stop_closes_microphone_and_recovers_if_stop_fails(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.state = 'recording'
        overlay.stream = Mock()
        stream = overlay.stream
        stream.stop.side_effect = OSError('device disconnected')
        overlay.frames = [b'audio']
        overlay.record_error = None
        overlay.show = Mock()

        overlay.stop_recording()

        stream.close.assert_called_once()
        self.assertIsNone(overlay.stream)
        self.assertEqual(overlay.state, 'idle')
        self.assertTrue(overlay.show.called)

    def test_parent_shutdown_releases_microphone_even_when_stop_fails(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.events = queue.Queue()
        overlay.state = 'idle'
        overlay.hide_at = None
        overlay.next_parent_check = 0
        overlay.parent_process = Mock()
        overlay.parent_process.is_running.return_value = False
        overlay.stream = Mock()
        stream = overlay.stream
        stream.stop.side_effect = OSError('device disconnected')
        overlay.root = Mock()

        overlay.tick()

        stream.close.assert_called_once()
        overlay.root.destroy.assert_called_once()
        overlay.root.after.assert_not_called()

    def test_paste_failure_keeps_copied_text_and_recovers(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.focus = (123, (1, 2))
        overlay.state = 'processing'
        overlay.pending_text = None
        overlay.button = Mock()
        overlay.show = Mock()
        with patch.object(dictation, 'ACTION', 'paste'), \
             patch.object(dictation.pyperclip, 'copy') as copy, \
             patch.object(dictation, 'focused_editable', return_value=overlay.focus), \
             patch.object(dictation, 'press_paste', side_effect=OSError('input unavailable')):
            overlay.complete('Texto de prueba')

        copy.assert_called_once_with('Texto de prueba')
        self.assertEqual(overlay.state, 'idle')
        self.assertIn('Ctrl + V', overlay.show.call_args.args[0])

    def test_focus_change_never_pastes_into_another_field(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.focus = (123, (1, 2))
        overlay.state = 'processing'
        overlay.pending_text = None
        overlay.button = Mock()
        overlay.show = Mock()
        with patch.object(dictation, 'ACTION', 'paste'), \
             patch.object(dictation.pyperclip, 'copy') as copy, \
             patch.object(dictation, 'focused_editable', return_value=(123, (3, 4))), \
             patch.object(dictation, 'press_paste') as paste:
            overlay.complete('Texto de prueba')
        copy.assert_called_once_with('Texto de prueba')
        paste.assert_not_called()

    def test_copy_only_never_pastes(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.focus = (123, (1, 2))
        overlay.state = 'processing'
        overlay.pending_text = None
        overlay.button = Mock()
        overlay.show = Mock()
        with patch.object(dictation, 'ACTION', 'clipboard'), \
             patch.object(dictation.pyperclip, 'copy') as copy, \
             patch.object(dictation, 'press_paste') as paste:
            overlay.complete('Texto de prueba')
        copy.assert_called_once_with('Texto de prueba')
        paste.assert_not_called()

    def test_clipboard_failure_preserves_text_for_retry(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.focus = None
        overlay.state = 'processing'
        overlay.pending_text = None
        overlay.button = Mock()
        overlay.show = Mock()
        with patch.object(dictation.pyperclip, 'copy', side_effect=[OSError('busy'), None]) as copy:
            overlay.complete('Texto recuperable')
            self.assertEqual(overlay.pending_text, 'Texto recuperable')
            overlay.retry_copy()
        self.assertEqual(copy.call_count, 2)
        self.assertIsNone(overlay.pending_text)
        self.assertIn('copiado', overlay.show.call_args.args[0].lower())

    def test_pending_text_is_not_replaced_by_new_recording(self):
        overlay = dictation.DictationOverlay.__new__(dictation.DictationOverlay)
        overlay.pending_text = 'Texto pendiente'
        overlay.show = Mock()
        with patch.object(dictation.sd, 'RawInputStream') as stream:
            overlay.start_recording()
        stream.assert_not_called()
        self.assertEqual(overlay.pending_text, 'Texto pendiente')
        self.assertIn('pendiente', overlay.show.call_args.args[0].lower())


if __name__ == '__main__':
    unittest.main()
