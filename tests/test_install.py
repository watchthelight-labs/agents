# <wtl> project: agents | file: tests/test_install.py | author: watchthelight </wtl>
import json
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = "python" if platform.system() == "Windows" else "python3"
PRE = "PYTHONIOENCODING=utf-8 " + PY + " ~/.claude/hooks/"


def install(home, only="settings"):
    r = subprocess.run([sys.executable, str(ROOT / "install" / "install.py"), "--home", str(home), "--only", only],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


def entries(settings, event, script):
    return [h for g in settings["hooks"][event] for h in g["hooks"] if script in h["command"]]


class MergeSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.path = self.home / ".claude" / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def read(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_second_run_changes_nothing(self):
        install(self.home)
        first = self.path.read_text(encoding="utf-8")
        self.assertIn("0 settings change(s)", install(self.home))
        self.assertEqual(self.path.read_text(encoding="utf-8"), first)

    def test_changed_command_replaces_the_old_entry(self):
        self.write({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": PRE + "guardrails.py --old-flag", "timeout": 3}]}]}})
        install(self.home)
        found = entries(self.read(), "PreToolUse", "guardrails.py")
        self.assertEqual([h["command"] for h in found], [PRE + "guardrails.py"])
        self.assertEqual(found[0]["timeout"], 15)
        install(self.home)
        self.assertEqual(len(entries(self.read(), "PreToolUse", "guardrails.py")), 1)

    def test_quoted_and_backslash_paths_are_recognised(self):
        for old in ('python "~/.claude/hooks/guardrails.py"', "python ~\\.claude\\hooks\\guardrails.py"):
            self.write({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": old}]}]}})
            install(self.home)
            found = entries(self.read(), "PreToolUse", "guardrails.py")
            self.assertEqual([h["command"] for h in found], [PRE + "guardrails.py"], old)

    def test_timeout_follows_the_template(self):
        self.write({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": PRE + "turn_end.py", "timeout": 1}]}]}})
        install(self.home)
        self.assertEqual(entries(self.read(), "Stop", "turn_end.py")[0]["timeout"], 60)

    def test_old_boot_part_goes_and_the_current_parts_stay(self):
        self.write({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": PRE + "wtl_boot.py oldpart"}]}]}})
        install(self.home)
        parts = [h["command"].rsplit(" ", 1)[1] for h in entries(self.read(), "SessionStart", "wtl_boot.py")]
        self.assertEqual(sorted(parts), ["infra", "people", "profile", "project", "threads"])

    def test_own_hooks_and_settings_are_left_alone(self):
        own = {"type": "command", "command": "my-tool --flag", "timeout": 7}
        self.write({"permissions": {"allow": ["Bash(ls)"]}, "env": {"MY_KEY": "1"},
                    "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [own]}], "Custom": [{"hooks": [own]}]}})
        install(self.home)
        s = self.read()
        self.assertEqual(s["permissions"], {"allow": ["Bash(ls)"]})
        self.assertEqual(s["env"]["MY_KEY"], "1")
        self.assertEqual(entries(s, "PreToolUse", "my-tool"), [own])
        self.assertEqual(s["hooks"]["Custom"], [{"hooks": [own]}])
        self.assertEqual(len(entries(s, "PreToolUse", "guardrails.py")), 1)

    def test_own_hook_sharing_a_group_with_a_stale_one_survives(self):
        own = {"type": "command", "command": "my-tool --flag"}
        stale = {"type": "command", "command": PRE + "guardrails.py --old-flag"}
        self.write({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [stale, own]}]}})
        install(self.home)
        s = self.read()
        self.assertEqual(entries(s, "PreToolUse", "my-tool"), [own])
        self.assertEqual(len(entries(s, "PreToolUse", "guardrails.py")), 1)


class CollectNeedsLegionRoot(unittest.TestCase):
    """collect.py reads the private project repo from $LEGION_ROOT and must say so when it is unset."""

    def run_collect(self, **env):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = Path(tmp.name) / ".config" / "agents"
        cfg.mkdir(parents=True)
        (cfg / "private.json").write_text(json.dumps({"replace": []}), encoding="utf-8")
        base = {"HOME": tmp.name, "USERPROFILE": tmp.name, "PATH": os.environ.get("PATH", ""),
                "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        base.update(env)
        return subprocess.run([sys.executable, str(ROOT / "install" / "collect.py"), "--only", "project", "--dry-run"],
                              capture_output=True, text=True, timeout=60, env=base, cwd=tmp.name)

    def test_unset_variable_stops_with_a_clear_message(self):
        r = self.run_collect()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("LEGION_ROOT is not set", r.stderr + r.stdout)

    def test_set_variable_is_used(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        r = self.run_collect(LEGION_ROOT=tmp.name)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("not set", r.stderr + r.stdout)
        self.assertIn("MISSING", r.stdout)


if __name__ == "__main__":
    unittest.main()
