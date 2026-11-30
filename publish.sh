#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID -ne 0 ]] || { echo 'Do not run with sudo.' >&2; exit 1; }
[[ -f LICENSE ]] || { echo 'First confirm code provenance and add an appropriate LICENSE; see CONTRIBUTING.md.' >&2; exit 1; }
repo='https://github.com/IvanGraf/thunderobot-911s-linux-rgb.git'
python3 -m unittest discover -s tests -v
for script in install.sh uninstall.sh publish.sh; do bash -n "$script"; done
if [[ ! -e .git ]]; then
  if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then echo 'Refusing to initialize inside another repository.' >&2; exit 1; fi
  git init -b main
fi
[[ $(git branch --show-current) == main ]] || { echo 'Switch to main first.' >&2; exit 1; }
if git remote get-url origin >/dev/null 2>&1; then
  [[ $(git remote get-url origin) == "$repo" && $(git remote get-url --push origin) == "$repo" ]] || { echo 'Unexpected origin; stopping.' >&2; exit 1; }
else
  git remote add origin "$repo"
fi
git diff --cached --quiet || { echo 'Existing staged changes: review them before publishing.' >&2; exit 1; }
# Only known project paths, no local config, logs, or home-directory data.
files=(README.md README.ru.md CHANGELOG.md CONTRIBUTING.md LICENSE .gitignore .github/workflows/tests.yml config.json thunderobot-kbd thunderobot_hotkeys.py install.sh uninstall.sh publish.sh systemd/thunderobot-hotkeys.service tests/test_backend.py tests/test_hotkeys.py tests/test_configure.py tests/test_audit_config.py tests/test_installation.py tests/test_state_recovery.py)
git add -- "${files[@]}"
git diff --cached --stat
if ! git diff --cached --quiet; then
  git commit -m "Publish Thunderobot Linux RGB"
fi
git push -u origin main
