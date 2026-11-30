#!/usr/bin/python3 -I
"""Configurable evdev hotkeys for Thunderobot 911S."""
import argparse
import colorsys
import fcntl
import json
import logging
import os
import tempfile
import shutil
import select
import stat
import subprocess
import time
from pathlib import Path

MODIFIERS = frozenset('KEY_LEFTALT KEY_RIGHTALT KEY_LEFTCTRL KEY_RIGHTCTRL KEY_LEFTSHIFT KEY_RIGHTSHIFT KEY_LEFTMETA KEY_RIGHTMETA'.split())
ACTIONS = frozenset(('toggle', 'dimmer', 'brighter', 'next', 'rainbow'))
BACKEND = '/usr/local/bin/thunderobot-kbd'
SYSTEMCTL = '/usr/bin/systemctl'
SERVICE = 'thunderobot-hotkeys.service'
LIFECYCLE_LOCK = Path('/run/thunderobot-kbd.install.lock')
MAX_RAINBOW_INTERVAL = 60
LOG = logging.getLogger('thunderobot-hotkeys')


def evdev_keycodes(ecodes):
    return {
        name: code
        for code, names in ecodes.bytype[ecodes.EV_KEY].items()
        for name in ((names,) if isinstance(names, str) else names)
        if name.startswith(('KEY_', 'BTN_')) and name not in ('KEY_MAX', 'KEY_CNT')
    }


def load_config(path, keycodes):
    cfg = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(cfg['keyboard'], str) or not cfg['keyboard'].strip():
        raise ValueError('keyboard must be a non-empty device name')
    mods = frozenset(keycodes[m] for m in MODIFIERS)
    bindings = {}
    for combo, action in cfg['bindings'].items():
        names = [s.strip() for s in combo.split('+')]
        if len(names) < 2 or len(set(names)) != len(names):
            raise ValueError(f'Invalid combination: {combo}')
        if any(m not in MODIFIERS for m in names[:-1]) or names[-1] in MODIFIERS:
            raise ValueError(f'Modifier(s) must precede the trigger: {combo}')
        if any(n not in keycodes for n in names) or action not in ACTIONS:
            raise ValueError(f'Unknown key or action: {combo}: {action}')
        signature = (frozenset(keycodes[n] for n in names[:-1]), keycodes[names[-1]])
        if signature in bindings:
            raise ValueError(f'Duplicate combination: {combo}')
        bindings[signature] = action
    timing_error = f'rainbow interval must be 0.08–{MAX_RAINBOW_INTERVAL} seconds; hue_step in (0, 1]'
    try:
        interval = float(cfg['rainbow']['interval'])
        step = float(cfg['rainbow']['hue_step'])
    except OverflowError as exc:
        raise ValueError(timing_error) from exc
    if not 0.08 <= interval <= MAX_RAINBOW_INTERVAL or not 0 < step <= 1:
        raise ValueError(timing_error)
    return cfg['keyboard'], mods, bindings, interval, step


ACTION_MENU = (
    ('toggle', 'Power / Вкл-выкл'),
    ('dimmer', 'Dim / Тусклее'),
    ('brighter', 'Brighten / Ярче'),
    ('next', 'Next color / Следующий цвет'),
    ('rainbow', 'Rainbow / Радуга'),
)


# Preserve the tested minimum ACPI interval; change only the hue increment.
RAINBOW_SPEEDS = (
    (0.25, 'Very slow / Очень медленно'),
    (0.5, 'Slow / Медленно'),
    (1.0, 'Normal / Обычно'),
    (2.0, 'Fast / Быстро'),
    (4.0, 'Very fast / Очень быстро'),
)


def replace_speed(cfg, choice):
    if type(choice) is not int or not 1 <= choice <= len(RAINBOW_SPEEDS):
        raise ValueError('Choose 1–5 / Выберите 1–5')
    factor = RAINBOW_SPEEDS[choice - 1][0]
    return {**cfg, 'rainbow': {**cfg['rainbow'], 'hue_step': round(0.008 * factor, 6)}}


def run_systemctl(*args, check=False):
    return subprocess.run(
        [SYSTEMCTL, '--system', *args, SERVICE], check=check,
        env={'PATH': '/usr/sbin:/usr/bin:/sbin:/bin'},
    )


def configure_speed(path, cfg, keycodes):
    print('Rainbow speed / Скорость радуги:')
    for i, (factor, label) in enumerate(RAINBOW_SPEEDS, 1):
        print(f'{i}. {factor:g}x — {label}')
    choice = input('Choose 1–5, 0 to cancel / Выберите 1–5, 0 — отмена: ').strip()
    if choice == '0':
        return
    if choice not in ('1', '2', '3', '4', '5'):
        raise ValueError('Choose 1–5 / Выберите 1–5')
    updated = replace_speed(cfg, int(choice))
    if input('Save? / Сохранить? [y/N]: ').strip().lower() not in ('y', 'yes', 'д', 'да'):
        print('Cancelled / Отменено')
        return
    backup = save_config(path, updated, keycodes)
    print(f'Saved / Сохранено. Backup / Копия: {backup}')
    if run_systemctl('is-active', '--quiet').returncode == 0:
        run_systemctl('restart', check=True)
    print('Activate rainbow again / Включите радугу снова.')


def replace_binding(cfg, action, combo, keycodes):
    """Return a new config; replace all bindings for the selected action."""
    if action not in ACTIONS:
        raise ValueError('Unknown action')
    def signature(text):
        parts = text.split('+')
        return frozenset(keycodes[n.strip()] for n in parts[:-1]), keycodes[parts[-1].strip()]
    wanted = signature(combo)
    for old, bound in cfg['bindings'].items():
        if bound != action and signature(old) == wanted:
            raise ValueError(f'Already assigned / Уже занято: {bound}')
    return {**cfg, 'bindings': {**{k: v for k, v in cfg['bindings'].items() if v != action}, combo: action}}


def save_config(path, cfg, keycodes):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix='.config-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(cfg, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        load_config(name, keycodes)
        # Unique backup; preserve the original before atomic replacement.
        backup_fd, backup = tempfile.mkstemp(prefix='config.json.backup-', dir=path.parent)
        os.close(backup_fd)
        shutil.copyfile(path, backup)
        os.chmod(name, 0o644)
        os.replace(name, path)
        return backup
    finally:
        if os.path.exists(name):
            os.unlink(name)


def capture_combo(keyboard, ecodes, timeout=15):
    mod_names = {ecodes.ecodes[n]: n for n in MODIFIERS}
    # Use canonical KEY_* names, not aliases with arbitrary ordering.
    names = {code: name for name, code in sorted(ecodes.ecodes.items(), reverse=True)
             if name.startswith('KEY_') and isinstance(code, int)}
    names.update(mod_names)
    deadline = time.monotonic() + timeout
    result = None
    keyboard.grab()
    try:
        held = set(keyboard.active_keys())
        armed = not held
        dropped = False
        while time.monotonic() < deadline:
            ready, _, _ = select.select([keyboard.fd], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            try:
                events = list(keyboard.read())
            except BlockingIOError:
                continue
            for event in events:
                if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_DROPPED:
                    dropped = True
                    result = None
                    armed = False
                    continue
                if dropped:
                    if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_REPORT:
                        held = set(keyboard.active_keys())
                        armed = not held
                        dropped = False
                    continue
                if event.type != ecodes.EV_KEY:
                    continue
                key, value = event.code, event.value
                if value == 0:
                    held.discard(key)
                    if not held:
                        if result is not None:
                            return result
                        armed = True
                elif value == 1:
                    if armed and key == ecodes.KEY_ESC and not held:
                        return None
                    if armed and result is None and key not in mod_names and key in names and held and held <= mod_names.keys():
                        result = '+'.join([*(mod_names[k] for k in sorted(held)), names[key]])
                    held.add(key)
        return None
    finally:
        keyboard.ungrab()


def configure(path, InputDevice, ecodes, list_devices):
    if os.geteuid() != 0:
        raise ValueError('Run with sudo / Запустите через sudo')
    # Shared with install and uninstall, including their rollback paths.
    # This replaces the per-config lock. No CLI state lock is held here.
    fd = os.open(LIFECYCLE_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'rb') as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError('Lifecycle lock must be a regular file')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another setup, install or uninstall is running / Настройка, установка или удаление уже выполняется') from None
        configure_locked(Path(path).resolve(strict=True), InputDevice, ecodes, list_devices)


def configure_locked(path, InputDevice, ecodes, list_devices):
    keycodes = evdev_keycodes(ecodes)
    load_config(path, keycodes)
    cfg = json.loads(path.read_text(encoding='utf-8'))
    print('Current shortcuts / Текущие сочетания:')
    for i, (action, label) in enumerate(ACTION_MENU, 1):
        combos = ', '.join(k for k, v in cfg['bindings'].items() if v == action) or '—'
        print(f'{i}. {label}: {combos}')
    rate = float(cfg['rainbow']['hue_step']) / 0.008
    print(f'6. Rainbow speed / Скорость радуги: ~{rate:.2g}x (configured / настройка)')
    choice = input('Choose 1–6, 0 to exit / Выберите 1–6, 0 — выход: ').strip()
    if choice == '6':
        return configure_speed(path, cfg, keycodes)
    if choice == '0':
        return
    if choice not in ('1', '2', '3', '4', '5'):
        raise ValueError('Choose 1–6 / Выберите 1–6')
    action = ACTION_MENU[int(choice)-1][0]
    for device in list_devices():
        keyboard = InputDevice(device)
        try:
            if keyboard.name != cfg['keyboard']:
                continue
            print('Hold Ctrl/Alt/Shift/Super + a key, then release all. Esc or 15s cancels.\n'
                  'Зажмите модификатор + клавишу и отпустите все. Esc или 15 сек — отмена.', flush=True)
            active = run_systemctl('is-active', '--quiet').returncode == 0
            # Stop the daemon while the keyboard is captured; restore its prior state even on cancellation.
            if active:
                run_systemctl('stop', check=True)
            try:
                combo = capture_combo(keyboard, ecodes)
                if combo is None:
                    print('Cancelled / Отменено')
                    return
                updated = replace_binding(cfg, action, combo, keycodes)
                print(f'{action}: {combo}')
                if input('Save? / Сохранить? [y/N]: ').strip().lower() not in ('y', 'yes', 'д', 'да'):
                    print('Cancelled / Отменено')
                    return
                backup = save_config(path, updated, keycodes)
                print(f'Saved / Сохранено. Backup / Копия: {backup}')
            finally:
                if active:
                    run_systemctl('start', check=True)
            return
        finally:
            keyboard.close()
    raise ValueError('Keyboard not found / Клавиатура не найдена')


class Hotkeys:
    def __init__(self, mods, bindings):
        self.mods, self.bindings = mods, bindings
        self.held = set()

    def reset(self, keys):
        self.held = set(keys) & self.mods

    def event(self, key, value):
        if key in self.mods:
            if value == 0:
                self.held.discard(key)
            elif value == 1:
                self.held.add(key)
            return None
        if value == 1:
            return self.bindings.get((frozenset(self.held), key))
        return None


class Controller:
    def __init__(self, interval, step):
        self.interval, self.step = interval, step
        self.rainbow = False
        self.hue = 0.0
        self.deadline = 0.0

    def run(self, *args):
        try:
            result = subprocess.run([BACKEND, *args], capture_output=True, text=True, timeout=5)
            if result.returncode:
                LOG.error('Backend %s failed (%s): %s', args, result.returncode, result.stderr.strip())
                return False
            return True
        except (OSError, subprocess.TimeoutExpired) as exc:
            LOG.error('Backend error: %s', exc)
            return False

    def action(self, action):
        if self.rainbow:
            self.rainbow = False
            self.run('restore-color')
            if action == 'rainbow':
                LOG.info('Rainbow: off')
                return
        if action == 'rainbow':
            if self.run('on'):
                self.rainbow = True
                self.deadline = time.monotonic()
                LOG.info('Rainbow: on')
            return
        if self.run(action):
            LOG.info('Hotkey: %s', action)

    def tick(self):
        if self.rainbow and time.monotonic() >= self.deadline:
            rgb = ''.join(f'{int(c * 255):02X}' for c in colorsys.hsv_to_rgb(self.hue, 1, 1))
            if not self.run('frame', rgb):
                self.rainbow = False
                return
            self.hue = (self.hue + self.step) % 1
            self.deadline = time.monotonic() + self.interval


def main():
    from evdev import InputDevice, ecodes, list_devices
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/thunderobot-kbd/config.json')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--configure', action='store_true')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    if args.configure:
        try:
            configure(args.config, InputDevice, ecodes, list_devices)
        except (ValueError, KeyError, TypeError, OSError, EOFError, subprocess.SubprocessError) as exc:
            parser.exit(1, f'Error: {exc}\n')
        except KeyboardInterrupt:
            parser.exit(130, '\nCancelled / Отменено\n')
        return
    try:
        name, mods, bindings, interval, step = load_config(args.config, evdev_keycodes(ecodes))
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        parser.error(str(exc))
    if args.check:
        LOG.info('Config valid: %s', args.config)
        return
    hotkeys = Hotkeys(mods, bindings)
    controller = Controller(interval, step)
    while True:
        keyboard = None
        for path in list_devices():
            try:
                dev = InputDevice(path)
                if dev.name == name and set(k for _, k in bindings).issubset(dev.capabilities().get(ecodes.EV_KEY, [])):
                    keyboard = dev
                    break
                dev.close()
            except OSError:
                continue
        if keyboard is None:
            time.sleep(2)
            continue
        try:
            LOG.info('Listening on %s: %s', keyboard.path, keyboard.name)
            hotkeys.reset(keyboard.active_keys())
            dropped = False
            while True:
                timeout = max(0, controller.deadline - time.monotonic()) if controller.rainbow else 1
                ready, _, _ = select.select([keyboard.fd], [], [], timeout)
                if ready:
                    try:
                        for event in keyboard.read():
                            if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_DROPPED:
                                dropped = True
                            elif dropped:
                                if event.type == ecodes.EV_SYN and event.code == ecodes.SYN_REPORT:
                                    hotkeys.reset(keyboard.active_keys())
                                    dropped = False
                            elif event.type == ecodes.EV_KEY:
                                action = hotkeys.event(event.code, event.value)
                                if action:
                                    controller.action(action)
                    except BlockingIOError:
                        pass
                controller.tick()
        except OSError as exc:
            LOG.warning('Keyboard disconnected: %s', exc)
            if controller.rainbow:
                controller.rainbow = False
                controller.run('restore-color')
            time.sleep(2)
        finally:
            keyboard.close()


if __name__ == '__main__':
    main()
