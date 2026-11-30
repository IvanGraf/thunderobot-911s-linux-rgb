import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from thunderobot_hotkeys import Hotkeys, Controller, MODIFIERS, load_config


class Tests(unittest.TestCase):
    def setUp(self):
        self.hk = Hotkeys({56, 29}, {(frozenset({56}), 73): 'rainbow'})

    def test_bare_ignored(self):
        self.assertIsNone(self.hk.event(73, 1))

    def test_alt_press(self):
        self.hk.event(56, 1)
        self.assertEqual(self.hk.event(73, 1), 'rainbow')

    def test_release(self):
        self.hk.event(56, 1)
        self.hk.event(56, 0)
        self.assertIsNone(self.hk.event(73, 1))

    def test_repeat_and_release_ignored(self):
        self.hk.event(56, 1)
        for value in (0, 2):
            self.assertIsNone(self.hk.event(73, value))

    def test_extra_modifier_ignored(self):
        self.hk.event(56, 1)
        self.hk.event(29, 1)
        self.assertIsNone(self.hk.event(73, 1))

    def test_reset(self):
        self.hk.reset([56])
        self.assertEqual(self.hk.event(73, 1), 'rainbow')
        self.hk.reset([])
        self.assertIsNone(self.hk.event(73, 1))

    def test_config(self):
        cfg = json.loads(Path('config.json').read_text())
        keys = sorted(MODIFIERS | {combo.split('+')[-1] for combo in cfg['bindings']})
        codes = {key: i for i, key in enumerate(keys)}
        self.assertEqual(len(load_config('config.json', codes)[2]), 5)
        cfg['bindings']['KEY_KP9'] = 'rainbow'
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'config.json'
            path.write_text(json.dumps(cfg))
            with self.assertRaises(ValueError):
                load_config(path, codes)

    def test_toggle_delegated_to_backend(self):
        c = Controller(.08, .008)
        with patch.object(c, 'run', return_value=True) as run:
            c.action('toggle')
            run.assert_called_once_with('toggle')

    def test_rainbow_frames_are_transient(self):
        c = Controller(.08, .008)
        with patch.object(c, 'run', return_value=True) as run:
            c.action('rainbow')
            c.tick()
            c.action('rainbow')
            self.assertEqual([x.args[0] for x in run.call_args_list], ['on', 'frame', 'restore-color'])
            self.assertFalse(c.rainbow)

    def test_manual_action_stops_rainbow(self):
        c = Controller(.08, .008)
        with patch.object(c, 'run', return_value=True):
            c.action('rainbow')
            self.assertTrue(c.rainbow)
            c.tick()
            c.action('next')
            self.assertFalse(c.rainbow)


if __name__ == '__main__':
    unittest.main()
