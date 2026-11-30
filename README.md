<div align="center">

# Thunderobot 911S · Linux RGB

**Bring your keyboard backlight back to life on Linux.**

[![Platform](https://img.shields.io/badge/platform-Linux-FCC624?logo=linux&logoColor=black)](https://www.kernel.org/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
![Version](https://img.shields.io/badge/version-1.0.1-blue)
[![Offline tests](https://github.com/IvanGraf/thunderobot-911s-linux-rgb/actions/workflows/tests.yml/badge.svg)](https://github.com/IvanGraf/thunderobot-911s-linux-rgb/actions/workflows/tests.yml)

[English](#overview) · [Русский](README.ru.md)

</div>

## Overview

A small, unofficial command-line utility and configurable hotkey daemon for controlling the RGB keyboard backlight on the THUNDEROBOT 911S. It uses the existing `acpi_call` kernel module and Linux evdev, not proprietary Windows software. No GUI is required.

- Power toggle and ten brightness levels
- Custom RGB colors and thirteen-color cycle
- Rainbow animation, without writing persistent state for every frame
- Interactive shortcut and rainbow speed setup; editable JSON configuration
- systemd integration, installation backups and offline unit tests

> **Compatibility and testing.** The owner verified all v1.0.1 functions on a THUNDEROBOT 911S (V150RNJS-HL, BIOS 1.07.07TQLM1) running Ubuntu 26.04 with kernel 7.0.0-38-generic. The independent final audit passed, all 58 offline tests passed, and the owner passed all 8 hardware checks. ACPI calls interact with firmware. Use only the matching hardware and BIOS.

## Compatibility

| Component | Original working setup |
| --- | --- |
| Manufacturer | THUNDEROBOT |
| Laptop | 911S |
| Mainboard | V150RNJS-HL |
| BIOS | 1.07.07TQLM1 |
| OS | Ubuntu 26.04 |
| Kernel | 7.0.0-38-generic |
| ACPI module | acpi-call 1.2.2 |

The CLI refuses firmware commands unless all four DMI fields (manufacturer, model, board, BIOS) match. Other Linux distributions, BIOS versions and laptop revisions are unverified. The daemon uses evdev directly, so it does not depend on GNOME/KDE or X11/Wayland APIs; those environments have not all been tested. Fn is not supported on the reported setup. Left Alt + numpad shortcuts are used instead.

## Quick start (Ubuntu/Debian)

These instructions use the official [v1.0.1 release](https://github.com/IvanGraf/thunderobot-911s-linux-rgb/releases/tag/v1.0.1). Use a private checkout from that release. Review the exact revision before running the installer. The checkout, its parent directories and the installed files must be protected from changes by other users. The installer executes source files as root and trusts system Python, its system packages and system tools. Run the scripts directly to use their privileged Bash shebangs.

```bash
sudo apt install git python3 python3-evdev acpi-call-dkms linux-headers-$(uname -r)
git clone --branch v1.0.1 --depth 1 --single-branch https://github.com/IvanGraf/thunderobot-911s-linux-rgb.git thunderobot-911s-linux-rgb-v1.0.1
cd thunderobot-911s-linux-rgb-v1.0.1
git status --short --untracked-files=all
git rev-parse HEAD
```

Check that the checkout is clean and that the commit matches the official release. Then run `sudo ./install.sh`.

If the DKMS module fails to build or load, check your running kernel headers, DKMS status and Secure Boot signing. Do not disable Secure Boot merely to run this utility.

The installer checks DMI, module availability and configuration. It saves previous files and service settings in `/var/backups/thunderobot-kbd.*`, preserves an existing configuration and stops any running hotkey service for manual checks. A fresh installation leaves startup disabled. An update preserves the previous startup setting, so finish the checks before rebooting. If you already use the tool, update from the same release checkout. For an existing configuration, correct any values rejected by the new limits before retrying. After the checks below, use `sudo /usr/bin/systemctl start thunderobot-hotkeys.service` to resume the service with its existing startup setting. Use `enable --now` if you also want it to start at boot.

If installation fails after files or service settings start changing, the installer attempts to restore them and reports any rollback failure. Keep the printed backup path. Power loss or SIGKILL can interrupt installation or rollback. Recover from that backup if needed.

```bash
sudo /usr/local/bin/thunderobot-kbd check
sudo /usr/local/bin/thunderobot-kbd on
sudo /usr/local/bin/thunderobot-kbd color 0000FF
sudo /usr/local/bin/thunderobot-kbd brightness 4
sudo /usr/local/bin/thunderobot-kbd off
sudo /usr/local/bin/thunderobot-kbd on
sudo /usr/bin/systemctl enable --now thunderobot-hotkeys.service
```

`check` verifies the hardware identity and presence of the ACPI interface, but does not send a firmware command. Stop testing if a command fails or the laptop behaves unexpectedly.

## Default shortcuts

Use the numeric keypad and **left Alt**.

| Shortcut | Action |
| --- | --- |
| `Alt` + `Num *` | Toggle backlight |
| `Alt` + `Num -` | Dim |
| `Alt` + `Num +` | Brighten |
| `Alt` + `Num /` | Next color |
| `Alt` + `Num 9` | Toggle rainbow |

Bare keys, extra modifiers and auto-repeat do not trigger shortcuts. The input device is not exclusively grabbed, so applications can still receive these key combinations.

## Change shortcuts — beginner guide

### Method 1: interactive setup (recommended)

```bash
sudo /usr/local/bin/thunderobot-kbd configure
```

1. Select the numbered action (1 power, 2 dim, 3 brighten, 4 next color, 5 rainbow).
2. Release the Enter key, then hold Ctrl, Alt, Shift or Super and press the desired key on the built-in keyboard. Release all keys. For example, left Alt + F9.
3. Check the detected combination and enter `y` to save. Esc or a 15-second timeout cancels recording; `0` exits the menu.
4. Try the new shortcut. If the hotkey service was running, it is stopped for capture and restarted afterward. Otherwise it remains stopped; enable it with `sudo /usr/bin/systemctl enable --now thunderobot-hotkeys.service`.

The setup temporarily takes exclusive access to the selected keyboard for at most 15 seconds, so record locally rather than over SSH. Existing shortcuts for the selected action are replaced; collisions with other actions are rejected. The old configuration is backed up. Any running rainbow animation stops when the service is restarted; its last frame may remain until the next static command.

### Rainbow speed

Run `sudo /usr/local/bin/thunderobot-kbd configure` and select **6 — Rainbow speed**. Choose 1 (0.25×), 2 (0.5×), 3 (1×, default), 4 (2×) or 5 (4×). Enter `y` to save or 0 to cancel at the speed selection. The old config is backed up and the service restarts if it was active. Turn rainbow on again using your shortcut to see the new speed. The speed preset changes `hue_step` only, not the ACPI frame interval or any bindings. The ratios are relative to the original hue step at the same interval; actual cycle duration depends on firmware and process latency.

### Method 2: edit JSON manually

Open a terminal (`Ctrl+Alt+T` on Ubuntu), then run:

```bash
sudo nano /etc/thunderobot-kbd/config.json
```

The default file looks like this:

```json
{
  "keyboard": "AT Translated Set 2 keyboard",
  "bindings": {
    "KEY_LEFTALT+KEY_KPASTERISK": "toggle",
    "KEY_LEFTALT+KEY_KPMINUS": "dimmer",
    "KEY_LEFTALT+KEY_KPPLUS": "brighter",
    "KEY_LEFTALT+KEY_KPSLASH": "next",
    "KEY_LEFTALT+KEY_KP9": "rainbow"
  },
  "rainbow": {"interval": 0.08, "hue_step": 0.008}
}
```

To move rainbow from numpad 9 to F9, change only `"KEY_LEFTALT+KEY_KP9": "rainbow"` to `"KEY_LEFTALT+KEY_F9": "rainbow"`. Keep the quotes and commas valid. Save with Ctrl+O, Enter, then exit with Ctrl+X.

| Physical key | Configuration name |
| --- | --- |
| Left / right Alt | `KEY_LEFTALT` / `KEY_RIGHTALT` |
| Left / right Ctrl | `KEY_LEFTCTRL` / `KEY_RIGHTCTRL` |
| Left / right Shift | `KEY_LEFTSHIFT` / `KEY_RIGHTSHIFT` |
| Left / right Super (Windows) | `KEY_LEFTMETA` / `KEY_RIGHTMETA` |
| Numpad *, -, +, / | `KEY_KPASTERISK`, `KEY_KPMINUS`, `KEY_KPPLUS`, `KEY_KPSLASH` |
| Numpad 0–9 | `KEY_KP0` … `KEY_KP9` |
| Number row 0–9 | `KEY_0` … `KEY_9` |
| F1–F12 | `KEY_F1` … `KEY_F12` |
| Letters A–Z | `KEY_A` … `KEY_Z` |
| Home / End / Insert / Delete | `KEY_HOME`, `KEY_END`, `KEY_INSERT`, `KEY_DELETE` |

Use Linux evdev names; for example, `KEY_LEFTCTRL+KEY_LEFTALT+KEY_R` for rainbow. The final key is the trigger and preceding keys are modifiers. Keep at least one modifier. Valid actions: `toggle`, `dimmer`, `brighter`, `next`, `rainbow`. Keep configuration and installed scripts root-owned. The rainbow interval is a minimum delay from 0.08 to 60 seconds. The hue step is a fraction of a full hue cycle greater than 0 and at most 1. Finish or cancel an open setup session before starting another. Make manual edits outside the interactive setup session.

```bash
sudo /usr/bin/python3 -I /usr/local/bin/thunderobot-hotkeys.py --check && sudo /usr/bin/systemctl restart thunderobot-hotkeys.service
```

## Command-line control

```bash
sudo /usr/local/bin/thunderobot-kbd toggle
sudo /usr/local/bin/thunderobot-kbd on
sudo /usr/local/bin/thunderobot-kbd off
sudo /usr/local/bin/thunderobot-kbd brighter
sudo /usr/local/bin/thunderobot-kbd dimmer
sudo /usr/local/bin/thunderobot-kbd brightness 0   # maximum; 9 is minimum
sudo /usr/local/bin/thunderobot-kbd color FF00FF
sudo /usr/local/bin/thunderobot-kbd next
sudo /usr/local/bin/thunderobot-kbd show
```

Presets: `red`, `orange`, `yellow`, `green`, `cyan`, `blue`, `purple`, `pink`, `white`.

The stored color, brightness and on/off state are software bookkeeping. The firmware interface provides no physical LED readback. If `show` reports `"uncertain": true` and `"enabled": null` after an interrupted or failed operation, use `sudo /usr/local/bin/thunderobot-kbd on` to resend both saved preferences and reestablish the software state. Use `off` first if you need to extinguish the LEDs. An explicit `off` while uncertain keeps the uncertainty marker until a successful `on`. The first run assumes the backlight is on; use `on` or `off` explicitly to synchronize it after a reboot or external change. Stopping rainbow normally restores the last static color. Manual hotkeys stop the animation. Stop the service before using independent CLI color commands during animation; abrupt service termination may leave the last frame visible. Only this utility's own ACPI accesses are serialized, not unrelated tools.

## Troubleshooting & uninstall

```bash
sudo journalctl -u thunderobot-hotkeys.service -b --no-pager
sudo /usr/local/bin/thunderobot-kbd check
dkms status
sudo ./uninstall.sh
```

Uninstall removes the installed CLI, daemon and unit; config, state, dependencies and backups remain. It does not automatically restore the earlier version. Restore backed-up files from the printed directory if required, then run `sudo /usr/bin/systemctl daemon-reload` and restore the previous enable/start state recorded in `previous-enabled` and `previous-active`. Avoid using two keyboard RGB drivers at the same time.

## Development

```bash
python3 -m unittest discover -s tests -v
for script in install.sh uninstall.sh publish.sh; do bash -n "$script"; done
```

Offline tests simulate input events and firmware calls. They never access actual ACPI or input devices. Hardware reports should include DMI model/board/BIOS, distro, kernel and observed behavior, without serial numbers or private data. No key text or telemetry is collected by this utility; the daemon reads input events as root and logs only recognized actions/errors.

## Maintainer notes

See [CONTRIBUTING.md](CONTRIBUTING.md) for publication and hardware testing.

## References & licensing

- [acpi_call](https://github.com/nix-community/acpi_call) — external kernel module, not bundled.
- [Clevo backlight documentation](https://github.com/gtozzi/clevo-backlight) — related WMBB protocol research; not a claim of compatibility with this project.
- [python-evdev](https://python-evdev.readthedocs.io/) — Linux input event interface.

See [LICENSE](LICENSE) for the distribution terms when present. Before adding that file, the maintainer must confirm the rights to redistribute the original local utility and all included code. Without a license file, no redistribution license is granted.

