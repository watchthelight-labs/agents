# <wtl> project: agents | file: tests/test_guardrails.py | author: watchthelight </wtl>
import json
import unittest

import _env
from _env import run_hook, reset_rules


def bash(cmd, cwd="C:/work"):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd, "session_id": "t1"}


class FailureIsLogged(unittest.TestCase):
    def tearDown(self):
        reset_rules()

    def test_bad_regex_is_logged_and_other_rules_still_run(self):
        rules = {"rules": [{"name": "broken", "tools": ["Bash"], "pattern": "(", "reason": "x"},
                           {"name": "good", "tools": ["Bash"], "pattern": "\\bfoo\\b", "reason": "no foo"}]}
        out, rows = run_hook("guardrails.py", bash("foo"), rules)
        self.assertIn("guardrail:good", out)
        errs = [r for r in rows if r.get("event") == "guardrail-error"]
        self.assertEqual([r["rule"] for r in errs], ["broken"])

    def test_bad_rule_shape_does_not_disable_the_rest(self):
        rules = {"rules": [{"name": "odd", "tools": 5, "pattern": "foo"},
                           {"name": "good", "tools": ["Bash"], "pattern": "\\bfoo\\b", "reason": "no foo"}]}
        out, rows = run_hook("guardrails.py", bash("foo"), rules)
        self.assertIn("guardrail:good", out)
        self.assertTrue(any(r.get("event") == "guardrail-error" and r["rule"] == "odd" for r in rows))

    def test_unreadable_rules_file_is_logged(self):
        out, rows = run_hook("guardrails.py", bash("foo"), "{not json")
        self.assertEqual(out, "")
        self.assertTrue(any(r.get("event") == "guardrail-error" for r in rows))

    def test_error_row_shows_in_the_cmdlog_tool(self):
        import subprocess, sys
        rules = {"rules": [{"name": "broken", "tools": ["Bash"], "pattern": "("}]}
        _, rows = run_hook("guardrails.py", bash("ls"), rules)
        self.assertEqual(rows[0]["cmd"], "guardrail-error: broken")
        kind = rows[0]["err"].split(":")[0]
        self.assertTrue(kind)
        env = dict(__import__("os").environ, PYTHONIOENCODING="utf-8")
        for grep in ("broken", kind):  # --grep looks at cmd and err
            r = subprocess.run([sys.executable, str(_env.CLAUDE / "hooks" / "cmdlog.py"), "--grep", grep],
                               capture_output=True, encoding="utf-8", env=env, timeout=30)
            self.assertIn("guardrail-error: broken", r.stdout)
        self.assertIn(kind, r.stdout)

    def test_error_row_does_not_carry_the_command(self):
        secret = "hunter2-" + "x" * 20
        rules = {"rules": [{"name": "broken", "tools": ["Bash"], "pattern": "("}]}
        _, rows = run_hook("guardrails.py", bash("echo " + secret), rules)
        self.assertNotIn(secret, json.dumps(rows))

    def test_good_rules_stay_quiet_and_unlogged(self):
        out, rows = run_hook("guardrails.py", bash("ls -la"), None)
        self.assertEqual((out, rows), ("", []))

    def run_in_copy(self, change):
        """The hook in a copy of the hooks folder that has no statusline.py; change(folder) breaks something first."""
        import os, shutil, subprocess, sys, tempfile
        home = tempfile.mkdtemp(prefix="agents-test-")
        try:
            dot = os.path.join(home, ".claude")
            shutil.copytree(os.path.join(str(_env.CLAUDE), "hooks"), os.path.join(dot, "hooks"))
            shutil.copy(os.path.join(str(_env.CLAUDE), "guardrails.json"), dot)
            change(os.path.join(dot, "hooks"))
            env = dict(os.environ, HOME=home, USERPROFILE=home)
            r = subprocess.run([sys.executable, os.path.join(dot, "hooks", "guardrails.py")],
                               input=json.dumps(bash("rm -rf C:/important")), capture_output=True, text=True, env=env, timeout=30)
            log = os.path.join(dot, "cmdlog.jsonl")
            rows = []
            if os.path.exists(log):
                with open(log, encoding="utf-8") as f:
                    rows = [json.loads(line) for line in f]
            return r.returncode, r.stdout, [x["event"] for x in rows]
        finally:
            shutil.rmtree(home, True)

    def test_a_helper_that_cannot_be_imported_is_logged(self):
        def cut(hooks):
            with open(hooks + "/cchooks.py", "w", encoding="utf-8") as f:
                f.write("import no_such_module_here\n")
        self.assertEqual(self.run_in_copy(cut), (0, "", ["guardrail-error"]))

    def test_the_rules_work_without_statusline(self):
        code, out, events = self.run_in_copy(lambda hooks: None)
        self.assertEqual((code, events), (0, ["guardrail"]))
        self.assertIn("guardrail:recursive-delete", out)

    def test_a_rule_for_bash_also_covers_fastsh(self):
        call = {"tool_name": "mcp__fastsh__run_batch", "tool_input": {"cmds": ["ls", "rm -rf C:/important"]}, "cwd": "C:/work"}
        self.assertIn("guardrail:recursive-delete", run_hook("guardrails.py", call, None)[0])
        call["tool_input"] = {"cmds": ["ls", "rm -rf /tmp/build"]}
        self.assertEqual(run_hook("guardrails.py", call, None)[0], "")


SCRATCH = "C:/Users/x/AppData/Local/Temp/claude/s1"


def denied(cmd, cwd="C:/work"):
    out, _ = run_hook("guardrails.py", bash(cmd, cwd), None)
    return "guardrail:" in out


class RecursiveDelete(unittest.TestCase):
    def test_cwd_in_the_scratchpad_does_not_excuse_another_target(self):
        self.assertTrue(denied("rm -rf C:/important", SCRATCH))

    def test_another_mention_of_tmp_does_not_excuse_the_target(self):
        self.assertTrue(denied("rm -rf C:/important && ls /tmp/x"))
        self.assertTrue(denied("echo /tmp/a; rm -rf C:/important"))
        self.assertTrue(denied("Remove-Item C:\\important -Recurse -Force; echo $TMPDIR/x"))

    def test_long_option_forms_are_caught(self):
        self.assertTrue(denied("rm --recursive --force C:/important"))
        self.assertTrue(denied("rm --force -r C:/important"))
        self.assertTrue(denied("rm -r --force C:/important"))

    def test_scratchpad_targets_stay_allowed(self):
        self.assertFalse(denied("rm -rf /tmp/build"))
        self.assertFalse(denied("rm -rf $TMPDIR/build"))
        self.assertFalse(denied("rm -rf " + SCRATCH + "/out"))
        self.assertFalse(denied("cd x && rm -rf /tmp/build && ls"))
        self.assertFalse(denied("rm --recursive --force /tmp/build"))

    def test_plain_deletes_stay_allowed(self):
        self.assertFalse(denied("rm -f C:/work/a.txt"))
        self.assertFalse(denied("rm -r C:/work/old"))
        self.assertFalse(denied("rm --force C:/work/a.txt"))


class ForcePush(unittest.TestCase):
    def test_forced_refspec_is_caught(self):
        self.assertTrue(denied("git push origin +main"))
        self.assertTrue(denied("git push origin HEAD:+main"))
        self.assertTrue(denied("git push origin +main:main"))

    def test_existing_forms_still_caught(self):
        self.assertTrue(denied("git push --force origin main"))
        self.assertTrue(denied("git push -f"))
        self.assertTrue(denied("git push --force-with-lease"))

    def test_normal_pushes_stay_allowed(self):
        self.assertFalse(denied("git push origin main"))
        self.assertFalse(denied("git push -u origin feature/a+b"))
        self.assertFalse(denied("git push --follow-tags"))


if __name__ == "__main__":
    unittest.main()
