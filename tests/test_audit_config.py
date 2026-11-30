import contextlib
import fcntl
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import thunderobot_hotkeys as hotkeys


class AuditConfigTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads(Path('config.json').read_text())
        names = hotkeys.MODIFIERS | {key.split('+')[-1] for key in self.cfg['bindings']}
        self.keys = {key: index for index, key in enumerate(sorted(names))}
        self.ecodes = SimpleNamespace(
            ecodes=self.keys, EV_KEY=1, bytype={1: {value: key for key, value in self.keys.items()}}
        )
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'config.json'

    def write_config(self):
        self.path.write_text(json.dumps(self.cfg))

    def test_timer_bounds(self):
        for value in (.079, .08, 60.0, 60.01, 1e100, 10**400, float('inf'), float('nan')):
            with self.subTest(value=value):
                self.cfg['rainbow']['interval'] = value
                self.write_config()
                if .08 <= value <= 60:
                    self.assertEqual(hotkeys.load_config(self.path, self.keys)[3], value)
                else:
                    with self.assertRaises(ValueError):
                        hotkeys.load_config(self.path, self.keys)

    def test_non_key_alias_and_sentinel_are_rejected(self):
        known = self.keys['KEY_KP9']
        self.keys.update(EV_LED=known, KEY_MAX=767)
        for trigger in ['EV_LED', 'KEY_MAX']:
            with self.subTest(trigger=trigger):
                self.cfg['bindings'] = {f'KEY_LEFTALT+{trigger}': 'rainbow'}
                self.write_config()
                with patch('sys.modules', {'evdev': SimpleNamespace(
                    ecodes=self.ecodes, InputDevice=None, list_devices=None
                )}), patch('sys.argv', ['daemon', '--config', str(self.path), '--check']), \
                    contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exit:
                        hotkeys.main()
                self.assertEqual(exit.exception.code, 2)

    def test_overlapping_configure_session_cannot_overwrite_first(self):
        self.write_config()

        attempted = False

        def answer(prompt):
            nonlocal attempted
            if prompt.startswith('Choose 1–6') and not attempted:
                attempted = True
                with self.assertRaisesRegex(ValueError, 'Another setup'):
                    hotkeys.configure(self.path, None, self.ecodes, None)
                return '6'
            if prompt.startswith('Choose 1–6'):
                return '0'
            if prompt.startswith('Choose 1–5'):
                return '5'
            return 'y'

        lock_path = self.path.parent / 'lifecycle.lock'

        def run_systemctl(args, **kwargs):
            if 'restart' in args:
                with lock_path.open('rb') as competing_process:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(competing_process, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return SimpleNamespace(returncode=0)

        with patch.object(hotkeys, 'LIFECYCLE_LOCK', lock_path), \
            patch.object(hotkeys.os, 'geteuid', return_value=0), \
            patch('builtins.input', side_effect=answer), \
            patch.object(hotkeys.subprocess, 'run', side_effect=run_systemctl) as systemctl, \
            contextlib.redirect_stdout(io.StringIO()):
            hotkeys.configure(self.path, None, self.ecodes, None)

        self.assertEqual(systemctl.call_count, 2)
        with lock_path.open('rb') as next_session:
            fcntl.flock(next_session, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.assertEqual(json.loads(self.path.read_text())['rainbow']['hue_step'], .032)
        self.assertEqual(len(list(self.path.parent.glob('config.json.backup-*'))), 1)


class AuditWorkflowTests(unittest.TestCase):
    def test_workflow_pins_official_verified_commits(self):
        workflow = Path('.github/workflows/tests.yml').read_text()
        self.assertEqual(
            [line.split('uses: ')[1].split()[0] for line in workflow.splitlines() if 'uses: ' in line],
            ['actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5',
             'actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065'],
        )

    def test_systemd_uses_isolated_python_and_absolute_exec_paths(self):
        unit = Path('systemd/thunderobot-hotkeys.service').read_text()
        self.assertIn('ExecStart=/usr/bin/python3 -I /usr/local/bin/thunderobot-hotkeys.py ', unit)
        self.assertIn('ExecStartPre=/usr/local/bin/thunderobot-kbd check', unit)
        self.assertEqual(Path('thunderobot_hotkeys.py').read_text().splitlines()[0], '#!/usr/bin/python3 -I')
