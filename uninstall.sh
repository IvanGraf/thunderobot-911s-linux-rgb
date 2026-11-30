#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run with sudo.' >&2; exit 1; }
if [[ -f /etc/systemd/system/thunderobot-hotkeys.service ]]; then
  systemctl disable --now thunderobot-hotkeys.service
fi
rm -f /etc/systemd/system/thunderobot-hotkeys.service /usr/local/bin/thunderobot-hotkeys.py /usr/local/bin/thunderobot-kbd
systemctl daemon-reload
printf '%s\n' 'Program removed. Config, state, dependencies and backups retained.'
