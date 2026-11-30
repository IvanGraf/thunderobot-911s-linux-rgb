import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
UNIT = "thunderobot-hotkeys.service"
TARGETS = {
    "/etc/thunderobot-kbd/config.json": "config.json",
    "/usr/local/bin/thunderobot-kbd": "thunderobot-kbd",
    "/usr/local/bin/thunderobot-hotkeys.py": "thunderobot_hotkeys.py",
    f"/etc/systemd/system/{UNIT}": f"systemd/{UNIT}",
}

# Shell scripts are run unprivileged against a disposable filesystem tree.
# Replace only the machine-specific dependencies and locations.
FAKE_COMMAND = r'''
import json
import os
from pathlib import Path
import subprocess
import sys

command = Path(sys.argv[0]).name
args = sys.argv[1:]
fixture = Path(os.environ["INSTALLATION_FIXTURE"])
state_path = fixture / "service.json"
state = json.loads(state_path.read_text())
unit_file = fixture / "etcs/systemd/system/thunderobot-hotkeys.service"
load = "loaded" if unit_file.exists() or state["active"] == "active" else "not-found"

def save():
    state_path.write_text(json.dumps(state))

def failed(operation):
    if state["faults"] and operation == state["faults"][0]:
        state["faults"].pop(0)
        save()
        return True
    return False

if command == "python3":
    with (fixture / "python-args.jsonl").open("a") as stream:
        stream.write(json.dumps(args) + "\n")
    sys.exit(0)

if command == "install":
    operation = "install:" + Path(args[-1]).name
    if failed(operation):
        # Model an interrupted copy leaving a partially written target.
        Path(args[-1]).write_text("partial")
        sys.exit(1)
    sys.exit(subprocess.call(["/usr/bin/install", *args]))

if args and args[0] == "--system":
    args.pop(0)
operation = args[0]
probe = fixture / "probe_setup.py"
if probe.exists() and operation in ("stop", "start", "disable", "daemon-reload"):
    result = subprocess.run(["/usr/bin/python3", "-I", "-B", str(probe), str(fixture)],
                            capture_output=True, text=True, timeout=5)
    with (fixture / "probe.log").open("a") as log:
        print(operation, result.returncode, result.stdout.strip(), file=log)
with (fixture / "systemctl.log").open("a") as stream:
    print(operation, file=stream)
if failed(operation):
    # These operations can fail after changing the system manager.
    if operation == "stop":
        state["active"] = "inactive"
    if operation == "disable":
        state["enabled"] = "disabled"
    save()
    sys.exit(1)

if operation == "show":
    if state.get("reloaded") and failed("show-after-reload"):
        sys.exit(1)
    print("LoadState=" + load)
    print("ActiveState=" + state["active"])
    print("UnitFileState=" + (state["enabled"] if load == "loaded" else ""))
    print("FragmentPath=" + (str(unit_file) if unit_file.exists() else ""))
    if load != "not-found" and not state.get("omit_pids"):
        print("MainPID=" + ("123" if state["active"] == "active" else "0"))
        print("ControlPID=0")
elif operation == "is-active":
    print(state["active"])
    sys.exit(0 if state["active"] == "active" else 3)
elif operation == "is-enabled":
    print(state["enabled"])
    sys.exit(0 if state["enabled"] in ("enabled", "enabled-runtime") else 1)
elif operation == "stop":
    if state.get("ignore_stop"):
        sys.exit(0)
    if load == "not-found":
        sys.exit(5)
    state["active"] = "inactive"
    save()
elif operation == "start":
    state["active"] = "active"
    save()
elif operation == "disable":
    state["enabled"] = "disabled"
    if "--now" in args:
        state["active"] = "inactive"
    save()
elif operation == "enable":
    state["enabled"] = "enabled-runtime" if "--runtime" in args else "enabled"
    save()
elif operation == "daemon-reload":
    state["reloaded"] = True
    save()
else:
    sys.exit(f"Unexpected systemctl operation {args!r}")
'''


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sources = self.root / "source"
        self.sources.mkdir()
        self.commands = self.root / "commands"
        self.commands.mkdir()
        for command in ("install", "systemctl", "python3"):
            fake = self.commands / command
            fake.write_text("#!/usr/bin/python3 -I\n" + FAKE_COMMAND)
            fake.chmod(0o755)
        for destination, source in TARGETS.items():
            self.target(destination).parent.mkdir(parents=True, exist_ok=True)
            file = self.sources / source
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("new " + source)
        (self.root / "backups").mkdir()
        (self.root / "run").mkdir()
        self.state_path = self.root / "service.json"

    def target(self, path):
        prefixes = {
            "/etc/": "etcs/",
            "/usr/local/bin/": "bin/",
            "/var/backups/": "backups/",
            "/run/": "run/",
        }
        for prefix, relative in prefixes.items():
            if path.startswith(prefix):
                return self.root / (relative + path.removeprefix(prefix))
        raise ValueError(path)

    def service(self, *, active="active", enabled="enabled", fault=None, subsequent_fault=None,
                ignore_stop=False, omit_pids=False):
        self.state_path.write_text(json.dumps(dict(
            active=active, enabled=enabled, ignore_stop=ignore_stop, omit_pids=omit_pids,
            faults=[fault for fault in (fault, subsequent_fault) if fault],
        )))

    def old_installation(self):
        for destination in TARGETS:
            target = self.target(destination)
            target.write_text("old " + target.name)
            target.chmod(0o640)

    def snapshot(self):
        return {
            destination: (target.read_bytes(), target.stat().st_mode & 0o777)
            for destination in TARGETS
            if (target := self.target(destination)).exists()
        }

    def run_script(self, name):
        text = (ROOT / name).read_text()
        replacements = {
            "/etc/": str(self.root / "etcs") + "/",
            "/usr/local/bin/": str(self.root / "bin") + "/",
            "/var/backups/": str(self.root / "backups") + "/",
            "/run/": str(self.root / "run") + "/",
            "/usr/bin/python3": str(self.commands / "python3"),
            "/usr/bin/systemctl": str(self.commands / "systemctl"),
        }
        for old, new in replacements.items():
            text = text.replace(old, new)
        text = text.replace("$EUID -eq 0", '$EUID -eq "$(id -u)"')
        path = self.sources / name
        path.write_text(text)
        path.chmod(0o755)
        test_path = str(self.commands) + ":/usr/bin:/bin"
        text = re.sub(r"(?m)^export PATH=.*$", "export PATH=" + shlex.quote(test_path), text)
        text = text.replace("env -i ", "env -i INSTALLATION_FIXTURE=" + shlex.quote(str(self.root)) + " ")
        path.write_text(text)
        self.assertNotRegex(text, r'(?m)(?<![\w/])/(?:etc/|usr/local/bin/|var/backups/|run/|usr/bin/(?:python3|systemctl)\b)')
        return subprocess.run(
            [str(path)], env={"PATH": test_path, "INSTALLATION_FIXTURE": str(self.root)},
            text=True, capture_output=True, timeout=15,
        )

    def add_setup_probe(self):
        (self.root / "probe_setup.py").write_text(
            "import importlib.util, sys\n"
            "from pathlib import Path\n"
            "from unittest.mock import patch\n"
            f"spec = importlib.util.spec_from_file_location('h', {str(ROOT / 'thunderobot_hotkeys.py')!r})\n"
            "h = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(h)\n"
            "root = Path(sys.argv[1])\n"
            "h.LIFECYCLE_LOCK = root / 'run/thunderobot-kbd.install.lock'\n"
            "with patch.object(h.os, 'geteuid', return_value=0), "
            "patch.object(h, 'configure_locked', side_effect=RuntimeError('setup entered')):\n"
            "    try:\n"
            "        h.configure(root / 'etcs/thunderobot-kbd/config.json', None, None, None)\n"
            "    except ValueError as error:\n"
            "        assert str(error).startswith('Another setup'), error\n"
            "        print('blocked')\n"
        )

    def test_setup_is_excluded_during_update_and_rollback(self):
        self.old_installation()
        self.service(fault="install:thunderobot-hotkeys.py")
        self.add_setup_probe()
        result = self.run_script("install.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Previous files and service state restored", result.stderr)
        self.assertEqual((self.root / "probe.log").read_text().splitlines(),
                         ["stop 0 blocked", "daemon-reload 0 blocked", "start 0 blocked"])

    def test_setup_is_excluded_during_uninstall(self):
        self.old_installation()
        self.service()
        self.add_setup_probe()
        result = self.run_script("uninstall.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "probe.log").read_text().splitlines(),
                         ["stop 0 blocked", "disable 0 blocked", "daemon-reload 0 blocked"])

    def test_installation_preflights_use_isolated_python(self):
        self.service(active="inactive", enabled="disabled")
        result = self.run_script("install.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = [json.loads(line) for line in (self.root / "python-args.jsonl").read_text().splitlines()]
        self.assertEqual(len(args), 3)
        self.assertTrue(all(invocation[0] == "-I" for invocation in args), args)

    def test_failure_restores_each_installation_file_and_manager_state(self):
        failures = [f"install:{Path(path).name}" for path in TARGETS if path != "/etc/thunderobot-kbd/config.json"]
        failures += ["stop", "daemon-reload", "show-after-reload"]
        for operation in failures:
            with self.subTest(operation=operation):
                self.old_installation()
                before = self.snapshot()
                self.service(fault=operation)
                result = self.run_script("install.sh")
                self.assertNotEqual(result.returncode, 0, result)
                self.assertEqual(self.snapshot(), before)
                state = json.loads(self.state_path.read_text())
                self.assertEqual((state["active"], state["enabled"]), ("active", "enabled"))

    def test_failure_removes_new_config_and_files(self):
        self.target("/etc/thunderobot-kbd/config.json").parent.rmdir()
        for fault in ("install:config.json", "install:thunderobot-kbd", "daemon-reload", "show-after-reload"):
            with self.subTest(fault=fault):
                self.service(active="inactive", enabled="disabled", fault=fault)
                self.assertNotEqual(self.run_script("install.sh").returncode, 0)
                self.assertEqual(self.snapshot(), {})
                self.assertFalse(self.target("/etc/thunderobot-kbd/config.json").parent.exists())

    def test_rollback_preserves_runtime_enablement_without_managing_links(self):
        self.old_installation()
        self.service(active="inactive", enabled="enabled-runtime", fault="daemon-reload")
        result = self.run_script("install.sh")
        self.assertNotEqual(result.returncode, 0, result)
        state = json.loads(self.state_path.read_text())
        self.assertEqual((state["active"], state["enabled"]), ("inactive", "enabled-runtime"))
        commands = (self.root / "systemctl.log").read_text().splitlines()
        self.assertNotIn("disable", commands)
        self.assertNotIn("enable", commands)

    def test_rollback_error_is_reported_with_recovery_copy(self):
        self.old_installation()
        self.service(fault="daemon-reload", subsequent_fault="start")
        result = self.run_script("install.sh")
        self.assertNotEqual(result.returncode, 0, result)
        self.assertIn("rollback was incomplete", result.stderr)
        saved = list((self.root / "backups").glob("thunderobot-kbd.*/**/thunderobot-kbd"))
        self.assertEqual([file.read_text() for file in saved if file.is_file()], ["old thunderobot-kbd"])

    def test_failed_previous_service_is_rejected_before_replacement(self):
        self.old_installation()
        before = self.snapshot()
        self.service(active="failed")
        result = self.run_script("install.sh")
        self.assertNotEqual(result.returncode, 0, result)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((self.root / "systemctl.log").read_text().splitlines(), ["show"])

    def test_directory_at_binary_destination_is_rejected_without_nested_writes(self):
        self.old_installation()
        self.service()
        target = self.target("/usr/local/bin/thunderobot-kbd")
        target.unlink()
        target.mkdir()
        result = self.run_script("install.sh")
        self.assertNotEqual(result.returncode, 0, result)
        self.assertEqual(list(target.iterdir()), [])
        self.assertEqual(json.loads(self.state_path.read_text())["active"], "active")

    def test_upgrade_preserves_config_bytes_and_mode(self):
        self.old_installation()
        self.service()
        before = self.snapshot()
        result = self.run_script("install.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = self.snapshot()
        config = "/etc/thunderobot-kbd/config.json"
        self.assertEqual(after[config], before[config])
        self.assertNotEqual(after["/usr/local/bin/thunderobot-kbd"], before["/usr/local/bin/thunderobot-kbd"])
        state = json.loads(self.state_path.read_text())
        self.assertEqual((state["active"], state["enabled"]), ("inactive", "enabled"))

    def test_uninstall_stops_running_service_without_unit_file(self):
        self.old_installation()
        self.target(f"/etc/systemd/system/{UNIT}").unlink()
        self.service()
        result = self.run_script("uninstall.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.state_path.read_text())["active"], "inactive")
        self.assertFalse(self.target("/usr/local/bin/thunderobot-kbd").exists())
        self.assertTrue(self.target("/etc/thunderobot-kbd/config.json").exists())

    def test_uninstall_refuses_success_or_file_removal_if_service_stays_active(self):
        self.old_installation()
        self.target(f"/etc/systemd/system/{UNIT}").unlink()
        self.service(ignore_stop=True)
        result = self.run_script("uninstall.sh")
        self.assertNotEqual(result.returncode, 0, result)
        self.assertNotIn("Program removed", result.stdout)
        self.assertTrue(self.target("/usr/local/bin/thunderobot-kbd").exists())

    def test_uninstall_is_idempotent_when_service_is_absent(self):
        self.service(active="inactive", enabled="disabled")
        result = self.run_script("uninstall.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stop", (self.root / "systemctl.log").read_text().splitlines())

    def test_uninstall_refuses_when_loaded_service_pids_cannot_be_verified(self):
        self.old_installation()
        self.service(omit_pids=True)
        result = self.run_script("uninstall.sh")
        self.assertNotEqual(result.returncode, 0, result)
        self.assertNotIn("Program removed", result.stdout)
        self.assertTrue(self.target("/usr/local/bin/thunderobot-kbd").exists())
