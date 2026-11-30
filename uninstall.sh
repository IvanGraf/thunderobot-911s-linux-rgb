#!/bin/bash -p
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $- == *p* && $EUID -eq 0 ]] || { echo 'Run with sudo ./uninstall.sh.' >&2; exit 1; }

systemctl() {
  env -i PATH="$PATH" /usr/bin/systemctl --system "$@"
}

# Keep a stable inode in root-controlled /run. Never truncate or remove it.
lock_file=/run/thunderobot-kbd.install.lock
if [[ -L $lock_file || ( -e $lock_file && ! -f $lock_file ) ]]; then
  echo 'Invalid lifecycle lock file.' >&2
  exit 1
fi
exec {operation_lock}>>"$lock_file"
flock -x "$operation_lock"

unit=thunderobot-hotkeys.service
unit_file=/etc/systemd/system/$unit

verify_stopped() {
  local properties key value state= main_pid= control_pid=
  properties=$(systemctl show --all --property=LoadState,ActiveState,MainPID,ControlPID "$unit") || return
  load_state=
  while IFS='=' read -r key value; do
    case $key in
      LoadState) load_state=$value ;;
      ActiveState) state=$value ;;
      MainPID) main_pid=$value ;;
      ControlPID) control_pid=$value ;;
    esac
  done <<< "$properties"
  if [[ $load_state == not-found ]]; then
    [[ $state == inactive && ${main_pid:-0} == 0 && ${control_pid:-0} == 0 ]]
  else
    [[ -n $load_state && ( $state == inactive || $state == failed ) &&
      $main_pid == 0 && $control_pid == 0 ]]
  fi
}

stop_status=0
stop_output=$(systemctl stop "$unit" 2>&1) || stop_status=$?
if ! verify_stopped || { (( stop_status != 0 )) && [[ $load_state != not-found ]]; }; then
  printf 'Could not verify that %s stopped. %s\n' "$unit" "$stop_output" >&2
  exit 1
fi
if [[ -e $unit_file || -L $unit_file ]]; then
  systemctl disable "$unit"
fi
rm -f -- "$unit_file" /usr/local/bin/thunderobot-hotkeys.py /usr/local/bin/thunderobot-kbd
systemctl daemon-reload
if ! verify_stopped; then
  printf 'Files removed, but could not verify that %s stopped.\n' "$unit" >&2
  exit 1
fi
printf '%s\n' 'Program removed. Config, state, dependencies and backups retained.'
