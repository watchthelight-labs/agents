# <wtl> project: agents | file: tests/test_skills.py | author: watchthelight </wtl>
"""Static checks on the skills: files they name must exist or have a named fallback."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted((ROOT / "claude" / "skills").glob("*/SKILL.md"))


class SkillPaths(unittest.TestCase):
    def test_slop_lint_always_comes_with_its_fallback(self):
        """slop_lint.py is not in this repo; every mention must say what to run when it is missing."""
        bad = []
        for f in SKILLS:
            lines = f.read_text(encoding="utf-8").splitlines()
            for i, l in enumerate(lines):
                if "slop_lint" in l and "lint_public.py" not in " ".join(lines[max(0, i - 2):i + 3]):
                    bad.append(f"{f.parent.name}:{i + 1}")
        self.assertEqual(bad, [])

    def test_skill_scripts_named_by_path_exist_in_the_repo(self):
        bad = []
        for f in SKILLS:
            for m in re.finditer(r"~/\.claude/skills/([\w-]+)/(scripts/[\w./-]+\.(?:py|js))", f.read_text(encoding="utf-8")):
                if m.group(1) != "humanize" and not (ROOT / "claude" / "skills" / m.group(1) / m.group(2)).is_file():
                    bad.append(f"{f.parent.name}: {m.group(0)}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
