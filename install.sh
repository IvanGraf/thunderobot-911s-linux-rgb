#!/bin/bash -p
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
unset CDPATH
[[ $- == *p* && $EUID -eq 0 ]] || { echo 'Run with sudo ./install.sh.' >&2; exit 1; }
source_dir=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)

systemctl() {
  env -i PATH="$PATH" /usr/bin/systemctl --system "$@"
}

# Coordinate installation and removal. /run is writable only by root.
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
config_dir=/etc/thunderobot-kbd
config=$config_dir/config.json
cli=/usr/local/bin/thunderobot-kbd
daemon=/usr/local/bin/thunderobot-hotkeys.py

# Reject directories and special files even before reading an existing config.
for destination in "$cli" "$daemon" "$config"; do
  if [[ ( -e $destination || -L $destination ) && ! -f $destination ]]; then
    printf 'Expected a regular file at %s.\n' "$destination" >&2
    exit 1
  fi
done

/usr/bin/python3 -I -c 'import evdev' || { echo 'Install python3-evdev first.' >&2; exit 1; }
/usr/bin/python3 -I "$source_dir/thunderobot-kbd" check
check_config=$source_dir/config.json
if [[ -e $config || -L $config ]]; then
  check_config=$config
fi
/usr/bin/python3 -I "$source_dir/thunderobot_hotkeys.py" --config "$check_config" --check

read_service_state() {
  local properties key value
  properties=$(systemctl show --all --property=LoadState,ActiveState,UnitFileState,FragmentPath "$unit") || return
  load_state=
  active_state=
  enabled_state=
  fragment_path=
  while IFS='=' read -r key value; do
    case $key in
      LoadState) load_state=$value ;;
      ActiveState) active_state=$value ;;
      UnitFileState) enabled_state=$value ;;
      FragmentPath) fragment_path=$value ;;
    esac
  done <<< "$properties"
  if [[ $load_state == not-found && $enabled_state == not-found ]]; then
    enabled_state=
  fi
  [[ -n $load_state && -n $active_state ]]
}

read_service_state
previous_load=$load_state
previous_active=$active_state
previous_enabled=$enabled_state
# A failed or transitioning service cannot be restored to an exact prior state.
case "$previous_load:$previous_active:$previous_enabled" in
  loaded:active:enabled|loaded:active:enabled-runtime|loaded:active:disabled|\
  loaded:inactive:enabled|loaded:inactive:enabled-runtime|loaded:inactive:disabled|\
  not-found:inactive:) ;;
  *) echo "Unsupported previous service state: $previous_load/$previous_active/$previous_enabled." >&2; exit 1 ;;
esac

# This installer can restore the project unit it owns, including its enablement.
# Abort before replacement if systemd is using a fragment from elsewhere.
if [[ $previous_load == loaded ]]; then
  [[ $fragment_path == "$unit_file" && -f $unit_file && ! -L $unit_file ]] ||
    { echo 'Expected the installed project unit at its standard path.' >&2; exit 1; }
elif [[ -e $unit_file || -L $unit_file ]]; then
  echo 'systemd and the unit file disagree. Reload the manager before installing.' >&2
  exit 1
fi

backup=$(mktemp -d /var/backups/thunderobot-kbd.XXXXXXXX)
for file in "$cli" "$daemon" "$unit_file" "$config"; do
  if [[ -e $file || -L $file ]]; then
    cp -a --parents -- "$file" "$backup"
  fi
done
printf '%s\n' "${previous_enabled:-not-found}" > "$backup/previous-enabled"
printf '%s\n' "$previous_active" > "$backup/previous-active"
printf 'Backup: %s\n' "$backup"

changed=()
made_config_dir=0

rollback() {
  local i file failed=0
  for (( i=${#changed[@]} - 1; i >= 0; i-- )); do
    file=${changed[i]}
    if [[ -e $backup$file || -L $backup$file ]]; then
      cp -a --remove-destination -T -- "$backup$file" "$file" || failed=1
    else
      rm -f -- "$file" || failed=1
    fi
  done
  if (( made_config_dir )) && [[ -d $config_dir ]]; then
    rmdir -- "$config_dir" || failed=1
  fi

  systemctl daemon-reload || failed=1
  if (( ! failed )) && [[ $previous_active == active ]]; then
    systemctl start "$unit" || failed=1
  fi
  if ! read_service_state ||
     [[ $load_state != "$previous_load" || $active_state != "$previous_active" ||
        $enabled_state != "$previous_enabled" ]]; then
    failed=1
  fi
  return "$failed"
}

finish_installation() {
  local status=$?
  trap - EXIT
  trap '' HUP INT TERM
  if (( status != 0 )); then
    if rollback; then
      printf 'Installation failed. Previous files and service state restored. Backup: %s\n' "$backup" >&2
    else
      printf 'Installation failed and rollback was incomplete. Recover from: %s\n' "$backup" >&2
    fi
  fi
  exit "$status"
}

replace_file() {
  local mode=$1 source=$2 destination=$3
  changed+=("$destination")
  install -T -m "$mode" -- "$source" "$destination"
}

trap finish_installation EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ $previous_active == active ]]; then
  systemctl stop "$unit"
  read_service_state
  [[ $active_state == inactive ]]
fi
if [[ ! -d $config_dir ]]; then
  made_config_dir=1
  mkdir -m 0755 -- "$config_dir"
fi
if [[ ! -e $config && ! -L $config ]]; then
  replace_file 0644 "$source_dir/config.json" "$config"
fi
replace_file 0755 "$source_dir/thunderobot-kbd" "$cli"
replace_file 0755 "$source_dir/thunderobot_hotkeys.py" "$daemon"
replace_file 0644 "$source_dir/systemd/$unit" "$unit_file"
systemctl daemon-reload
read_service_state
# Preserve custom enablement links, which disable would remove and enable
# would not recreate during rollback.
[[ $load_state == loaded && $fragment_path == "$unit_file" &&
   $active_state == inactive && $enabled_state == "${previous_enabled:-disabled}" ]]
trap - EXIT HUP INT TERM
printf '%s\n' 'Installed. The service is stopped and previous boot enablement was preserved.'
printf '%s\n' 'Test the CLI before rebooting, then start hotkeys: sudo /usr/bin/systemctl start thunderobot-hotkeys.service'
