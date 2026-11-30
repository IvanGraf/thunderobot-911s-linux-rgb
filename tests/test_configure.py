import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from thunderobot_hotkeys import MODIFIERS, replace_binding, save_config, capture_combo, replace_speed, configure_speed


class ConfigureTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(Path('config.json').read_text())
        names = MODIFIERS | {c.split('+')[-1] for c in self.cfg['bindings']} | {'KEY_F9', 'KEY_ESC', 'KEY_A'}
        self.codes = {n: i + 1 for i, n in enumerate(sorted(names))}
        self.ec = SimpleNamespace(ecodes=self.codes, EV_KEY=1, EV_SYN=0, SYN_DROPPED=3, SYN_REPORT=0, KEY_ESC=self.codes['KEY_ESC'])

    def test_change_only_selected_action(self):
        updated = replace_binding(self.cfg, 'rainbow', 'KEY_LEFTALT+KEY_F9', self.codes)
        self.assertNotIn('KEY_LEFTALT+KEY_KP9', updated['bindings'])
        self.assertEqual(updated['bindings']['KEY_LEFTALT+KEY_F9'], 'rainbow')
        self.assertEqual(len(updated['bindings']), 5)
        self.assertEqual(len(self.cfg['bindings']), 5)

    def test_conflict(self):
        with self.assertRaises(ValueError):
            replace_binding(self.cfg, 'rainbow', 'KEY_LEFTALT+KEY_KPPLUS', self.codes)

    def test_atomic_save_and_backup(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'config.json'
            original = json.dumps(self.cfg)
            path.write_text(original)
            updated = replace_binding(self.cfg, 'rainbow', 'KEY_LEFTALT+KEY_F9', self.codes)
            backup = save_config(path, updated, self.codes)
            self.assertEqual(Path(backup).read_text(), original)
            self.assertEqual(json.loads(path.read_text()), updated)

    def test_invalid_save_preserves_original(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'config.json'
            original = json.dumps(self.cfg)
            path.write_text(original)
            bad = {**self.cfg, 'bindings': {'KEY_F9': 'rainbow'}}
            with self.assertRaises(ValueError):
                save_config(path, bad, self.codes)
            self.assertEqual(path.read_text(), original)

    def capture(self, sequence, active=()):
        dev = Mock(fd=10)
        dev.active_keys.return_value = list(active)
        dev.read.return_value = [SimpleNamespace(type=1, code=self.codes[k], value=v) for k,v in sequence]
        with patch('thunderobot_hotkeys.select.select', side_effect=[([10], [], []), ([], [], [])]):
            result = capture_combo(dev, self.ec)
        dev.grab.assert_called_once()
        dev.ungrab.assert_called_once()
        return result

    def test_capture_chord(self):
        self.assertEqual(self.capture([('KEY_LEFTALT',1),('KEY_F9',1),('KEY_F9',0),('KEY_LEFTALT',0)]), 'KEY_LEFTALT+KEY_F9')

    def test_bare_not_captured(self):
        self.assertIsNone(self.capture([('KEY_F9',1),('KEY_F9',0)]))

    def test_cancel(self):
        self.assertIsNone(self.capture([('KEY_ESC',1)]))

    def test_initial_held_ignored(self):
        self.assertEqual(self.capture([('KEY_F9',1),('KEY_F9',0),('KEY_LEFTALT',0),('KEY_LEFTALT',1),('KEY_F9',1),('KEY_F9',0),('KEY_LEFTALT',0)], [self.codes['KEY_LEFTALT']]), 'KEY_LEFTALT+KEY_F9')

    def test_speed_presets_keep_bindings_and_interval(self):
        for choice, step in enumerate((.002, .004, .008, .016, .032), 1):
            updated = replace_speed(self.cfg, choice)
            self.assertEqual(updated['rainbow'], {'interval': .08, 'hue_step': step})
            self.assertEqual(updated['bindings'], self.cfg['bindings'])
        self.assertEqual(self.cfg['rainbow']['hue_step'], .008)

    def test_invalid_speed(self):
        for choice in (0, 6, True, 2.5):
            with self.assertRaises(ValueError):
                replace_speed(self.cfg, choice)

    def test_speed_cancel_and_decline(self):
        for answers in (['0'], ['5', 'n']):
            with patch('builtins.input', side_effect=answers), patch('thunderobot_hotkeys.save_config') as save, patch('thunderobot_hotkeys.subprocess.run') as run:
                configure_speed('unused', self.cfg, self.codes)
                save.assert_not_called()
                run.assert_not_called()

    def test_speed_save_active_service(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'config.json'
            original = json.dumps(self.cfg)
            path.write_text(original)
            with patch('builtins.input', side_effect=['5', 'y']), patch('thunderobot_hotkeys.subprocess.run', return_value=SimpleNamespace(returncode=0)) as run:
                configure_speed(path, self.cfg, self.codes)
            self.assertEqual(json.loads(path.read_text())['rainbow']['hue_step'], .032)
            self.assertEqual(json.loads(path.read_text())['bindings'], self.cfg['bindings'])
            self.assertEqual(next(Path(d).glob('config.json.backup-*')).read_text(), original)
            run.assert_called_with(
                ['/usr/bin/systemctl', '--system', 'restart', 'thunderobot-hotkeys.service'],
                check=True, env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin'},
            )

    def test_speed_save_inactive_service(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'config.json'
            path.write_text(json.dumps(self.cfg))
            with patch('builtins.input', side_effect=['1', 'y']), patch('thunderobot_hotkeys.subprocess.run', return_value=SimpleNamespace(returncode=3)) as run:
                configure_speed(path, self.cfg, self.codes)
            self.assertEqual(json.loads(path.read_text())['rainbow']['hue_step'], .002)
            run.assert_called_once_with(
                ['/usr/bin/systemctl', '--system', 'is-active', '--quiet', 'thunderobot-hotkeys.service'],
                check=False, env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin'},
            )

    def test_speed_preserves_custom_interval(self):
        self.cfg['rainbow']['interval'] = .2
        self.assertEqual(replace_speed(self.cfg, 5)['rainbow']['interval'], .2)
