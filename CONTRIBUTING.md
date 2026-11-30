# Maintainer checklist / Памятка владельцу

## Before public release / Перед публичным релизом

- Confirm that you have the right to redistribute the original backend and all included code. If all code is yours or independently written for you and compatible with the intended license, add an appropriate LICENSE (MIT is one option). If code was copied, retain required notices and comply with its license. Do not publish unlicensed third-party code.
- Physically test all five default shortcuts, bare keys, custom binding capture, conflict and cancel; test service restart and a CLI color. Verify rainbow starts and stops at slow and fast presets, and that configuration changes preserve bindings. Record actual results in README. Do not claim compatibility with other hardware.
- Run `python3 -m unittest discover -s tests -v` and review `git diff`.

## Publish / Публикация

Create an empty GitHub repository named `IvanGraf/thunderobot-911s-linux-rgb` (no auto-generated README or license). Install Git and authenticate via your preferred GitHub method. For HTTPS, the GitHub CLI is convenient:

```bash
sudo apt install git gh
gh auth login
gh auth setup-git
```

Set Git author identity if needed. If desired, use the noreply address shown in your GitHub email settings. After the above checklist and adding LICENSE, run as your normal user:

```bash
bash publish.sh
```

The script runs tests, stages only known project paths, commits and pushes main. It does not force push or create a release. If the remote already has unrelated history, the push will be rejected; reconcile manually. Review the project before publishing. The repository owner controls topics and public visibility.

