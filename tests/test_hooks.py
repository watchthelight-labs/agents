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


if __name__ == "__main__":
    unittest.main()
