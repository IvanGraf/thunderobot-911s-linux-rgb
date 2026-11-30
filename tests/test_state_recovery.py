import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call, patch

from test_backend import b


class StateRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.contexts = contextlib.ExitStack()
        self.addCleanup(self.contexts.close)
        self.directory = Path(self.contexts.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.directory / 'state.json'
        self.path.write_text(json.dumps({'brightness': 3, 'color': '123456', 'enabled': False}))
        self.contexts.enter_context(patch.object(b, 'STATE_DIR', self.directory))
        self.contexts.enter_context(patch.object(b, 'verify_hardware'))
        self.contexts.enter_context(patch.object(b, 'ensure_module'))
        self.acpi = self.contexts.enter_context(patch.object(b, 'acpi'))
        self.contexts.enter_context(patch.object(b.os, 'geteuid', return_value=0))
        path_class = type(self.directory)
        lstat = path_class.lstat

        def owned_state_dir(path, *args, **kwargs):
            info = lstat(path, *args, **kwargs)
            if path == self.directory:
                return SimpleNamespace(st_mode=info.st_mode, st_uid=0)
            return info

        self.contexts.enter_context(patch.object(path_class, 'lstat', owned_state_dir))

    def run_cli(self, *args):
        output, error = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', ['thunderobot-kbd', *args]):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
                try:
                    b.main()
                except SystemExit as exc:
                    return exc.code, output.getvalue(), error.getvalue()
        return 0, output.getvalue(), error.getvalue()

    def persisted(self):
        return json.loads(self.path.read_text())

    def test_failed_second_acpi_write_blocks_relative_actions_until_full_on(self):
        observations = []

        def simulate_acpi(word):
            observations.append((word, self.persisted().get('uncertain')))
            if word == '0xD0003000':
                raise RuntimeError('simulated ACPI result failure')

        self.acpi.side_effect = simulate_acpi
        self.assertEqual(self.run_cli('on')[0], 1)
        self.assertEqual(observations, [('0xF0561234', True), ('0xD0003000', True)])
        self.assertTrue(self.persisted().get('uncertain'))
        self.assertIsNone(json.loads(self.run_cli('show')[1])['enabled'])
        self.acpi.reset_mock(side_effect=True)

        self.assertEqual(self.run_cli('toggle')[0], 1)
        self.assertEqual(self.run_cli('frame', 'FF0000')[0], 1)
        self.acpi.assert_not_called()

        self.assertEqual(self.run_cli('off')[0], 0)
        self.acpi.assert_called_once_with('0xD000A000')
        self.assertTrue(self.persisted().get('uncertain'))

        self.acpi.reset_mock()
        self.assertEqual(self.run_cli('on')[0], 0)
        self.assertEqual(self.acpi.call_args_list, [call('0xF0561234'), call('0xD0003000')])
        self.assertEqual(self.persisted(), {'brightness': 3, 'color': '123456', 'enabled': True})

    def test_color_from_off_leaves_marker_if_enabling_fails(self):
        self.acpi.side_effect = [None, RuntimeError('simulated brightness write failure')]
        self.assertEqual(self.run_cli('color', '0000FF')[0], 1)
        self.assertEqual(self.acpi.call_args_list, [call('0xF0FF0000'), call('0xD0003000')])
        self.assertEqual(self.persisted(), {
            'brightness': 3, 'color': '123456', 'enabled': False, 'uncertain': True,
        })

    def test_interrupted_command_leaves_marker(self):
        self.acpi.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_cli('on')
        self.assertTrue(self.persisted().get('uncertain'))

    def test_failed_final_state_write_leaves_marker(self):
        save_state = b.save_state

        def save_only_marker(state):
            if not state.get('uncertain'):
                raise OSError('simulated final persistence failure')
            save_state(state)

        with patch.object(b, 'save_state', side_effect=save_only_marker):
            self.assertEqual(self.run_cli('on')[0], 1)
        self.assertEqual(self.acpi.call_count, 2)
        self.assertTrue(self.persisted().get('uncertain'))

    def test_failed_marker_write_prevents_acpi(self):
        with patch.object(b, 'save_state', side_effect=OSError('simulated marker failure')):
            self.assertEqual(self.run_cli('on')[0], 1)
        self.acpi.assert_not_called()
        self.assertEqual(self.persisted(), {'brightness': 3, 'color': '123456', 'enabled': False})

    def test_successful_frame_does_not_rewrite_state(self):
        self.assertEqual(self.run_cli('on')[0], 0)
        state_inode = self.path.stat().st_ino
        self.acpi.reset_mock()
        self.assertEqual(self.run_cli('frame', 'FF0000')[0], 0)
        self.acpi.assert_called_once_with('0xF000FF00')
        self.assertEqual(self.path.stat().st_ino, state_inode)
        self.assertEqual(self.persisted(), {'brightness': 3, 'color': '123456', 'enabled': True})

    def test_reported_transient_failure_sets_uncertainty(self):
        self.assertEqual(self.run_cli('on')[0], 0)
        self.acpi.side_effect = RuntimeError('simulated failed frame')
        self.assertEqual(self.run_cli('frame', 'FF0000')[0], 1)
        self.assertTrue(self.persisted().get('uncertain'))

    def test_configure_uses_isolated_system_python(self):
        with patch.object(b.subprocess, 'run') as run:
            self.assertEqual(self.run_cli('configure')[0], 0)
        run.assert_called_once_with(
            ['/usr/bin/python3', '-I', '/usr/local/bin/thunderobot-hotkeys.py', '--configure'],
            check=True,
        )


class BackendStartupTests(unittest.TestCase):
    def test_module_loader_uses_absolute_tool_and_trusted_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            interface = Path(temporary) / 'acpi-call'

            def simulate_modprobe(*args, **kwargs):
                interface.touch()

            with patch.object(b, 'CALL', interface):
                with patch.object(b.subprocess, 'run', side_effect=simulate_modprobe) as run:
                    b.ensure_module()
        run.assert_called_once_with(
            ['/usr/sbin/modprobe', 'acpi_call'], check=True, timeout=15,
            env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin'},
        )
