#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID -eq 0 ]] || { echo 'Run with sudo.' >&2; exit 1; }
/usr/bin/python3 -c 'import evdev' || { echo 'Install python3-evdev first.' >&2; exit 1; }
/usr/bin/python3 thunderobot-kbd check
config=/etc/thunderobot-kbd/config.json
check_config=config.json
[[ ! -e $config ]] || check_config=$config
/usr/bin/python3 thunderobot_hotkeys.py --config "$check_config" --check
backup=$(mktemp -d /var/backups/thunderobot-kbd.XXXXXXXX)
for file in /usr/local/bin/thunderobot-kbd /usr/local/bin/thunderobot-hotkeys.py /etc/systemd/system/thunderobot-hotkeys.service "$config"; do
  if [[ -e $file ]]; then cp -a --parents "$file" "$backup"; fi
done
systemctl is-enabled thunderobot-hotkeys.service > "$backup/previous-enabled" 2>&1 || true
systemctl is-active thunderobot-hotkeys.service > "$backup/previous-active" 2>&1 || true
printf 'Backup: %s\n' "$backup"
if systemctl is-active --quiet thunderobot-hotkeys.service; then systemctl stop thunderobot-hotkeys.service; fi
install -d -m 0755 /etc/thunderobot-kbd
if [[ ! -e $config ]]; then install -m 0644 config.json "$config"; fi
install -m 0755 thunderobot-kbd /usr/local/bin/thunderobot-kbd
install -m 0755 thunderobot_hotkeys.py /usr/local/bin/thunderobot-hotkeys.py
install -m 0644 systemd/thunderobot-hotkeys.service /etc/systemd/system/thunderobot-hotkeys.service
systemctl daemon-reload
systemctl disable thunderobot-hotkeys.service
printf '%s\n' 'Installed. Test CLI manually, then enable hotkeys: sudo systemctl enable --now thunderobot-hotkeys.service'
