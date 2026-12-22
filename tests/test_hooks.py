# <wtl> project: agents | file: tests/test_hooks.py | author: watchthelight </wtl>
import json
import os
import unittest

import _env  # noqa: F401  (must come first: sets the scratch home)


def transcript(tmp, tool_names):
    """A transcript with one real prompt, one assistant turn calling each named tool."""
    rows = [{"timestamp": "t", "type": "user", "message": {"content": "do the thing please"}}]
    for n in tool_names:
        rows.append({"timestamp": "t", "type": "assistant",
                     "message": {"content": [{"type": "tool_use", "name": n, "input": {}}]}})
    path = os.path.join(tmp, "t.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(r) + "\n" for r in rows))
    return path


class Nudge(unittest.TestCase):
    def since_save(self, names):
        import wtl_nudge
        state = {"offset": 0, "since_save": 0, "nudged_at": 0}
        wtl_nudge.scan(transcript(str(_env.HOME), names), state)
        return state["since_save"]

    def test_watchthelight_remember_resets_the_counter(self):
        self.assertEqual(self.since_save(["mcp__watchthelight__remember"]), 0)

    def test_connector_name_of_watchthelight_resets_the_counter(self):
        self.assertEqual(self.since_save(["mcp__claude_ai_watchthelight__remember"]), 0)

    def test_remember_of_another_server_does_not_reset(self):
        self.assertEqual(self.since_save(["mcp__claude_ai_N_O_V_A__remember"]), 1)

    def test_other_watchthelight_tools_do_not_reset(self):
        self.assertEqual(self.since_save(["mcp__watchthelight__search_memory", "Bash"]), 1)


BEARER = "Authorization: Bearer " + "A1b2C3d4" * 5
GH = "ghp_" + "a1B2c3D4e5" * 4


def post(cmd, err=""):
    return {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
            "tool_response": {"stderr": err}, "cwd": "C:/work", "session_id": "s1"}


class Retention(unittest.TestCase):
    def test_precompact_removes_old_state_files_only(self):
        import time
        state = _env.CLAUDE / "compact-state"
        state.mkdir(exist_ok=True)
        old, new = state / "old-session.md", state / "new-session.md"
        old.write_text("x")
        new.write_text("x")
        t = time.time() - 60 * 24 * 3600
        os.utime(old, (t, t))
        tp = transcript(str(_env.HOME), [])
        _env.run_hook("compact_guard.py", {"hook_event_name": "PreCompact", "session_id": "cur",
                                           "transcript_path": tp})
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertTrue((state / "cur.md").exists())


if __name__ == "__main__":
    unittest.main()
