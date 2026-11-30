import importlib.machinery
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader('backend', 'thunderobot-kbd')
spec = importlib.util.spec_from_loader(loader.name, loader)
b = importlib.util.module_from_spec(spec)
loader.exec_module(b)

class BackendTests(unittest.TestCase):
    def test_encoding(self):
        self.assertEqual(b.color_word('123456'), '0xF0561234')
        self.assertEqual(b.brightness_word(0), '0xD0000000')
        self.assertEqual(b.brightness_word(10), '0xD000A000')

    def test_unsupported_hardware(self):
        with tempfile.TemporaryDirectory() as root, patch.object(b, 'DMI', Path(root)):
            for k, v in b.EXPECTED.items():
                (Path(root)/k).write_text(v)
            b.verify_hardware()
            (Path(root)/'bios_version').write_text('different')
            with self.assertRaises(RuntimeError): b.verify_hardware()

    def test_toggle_persistent(self):
        state = dict(brightness=3,color='123456',enabled=True)
        with patch.object(b, 'acpi') as call:
            self.assertTrue(b.apply('toggle', None, state))
            self.assertFalse(state['enabled'])
            call.assert_called_with('0xD000A000')
            b.apply('toggle', None, state)
            self.assertTrue(state['enabled'])
            call.assert_called_with('0xD0003000')

    def test_frame_does_not_change_state(self):
        state = dict(brightness=3,color='123456',enabled=True)
        with patch.object(b, 'acpi') as call:
            self.assertFalse(b.apply('frame','FF0000',state))
            self.assertEqual(state['color'],'123456')
            call.assert_called_once_with('0xF000FF00')

    def test_legacy_not_executed(self):
        with tempfile.TemporaryDirectory() as root, patch.object(b, 'STATE_DIR', Path(root)):
            (Path(root)/'state').write_text('brightness=4\ncolor=abcdef\n$(touch /tmp/should-not-exist)\n')
            state = b.load_state()
            self.assertEqual(state, dict(brightness=4,color='ABCDEF',enabled=True))
            b.save_state(state)
            self.assertEqual(b.load_state(), state)

    def test_failed_call_does_not_toggle(self):
        state = dict(brightness=3,color='123456',enabled=True)
        with patch.object(b, 'acpi', side_effect=RuntimeError('failed')):
            with self.assertRaises(RuntimeError): b.apply('toggle', None, state)
        self.assertTrue(state['enabled'])
