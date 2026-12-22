# <wtl> project: agents | file: tests/_env.py | author: watchthelight </wtl>
"""Shared test setup: a scratch home with the repo's hooks, guardrails.json and statusline.py in ~/.claude.

Import this before any hook module. Hooks read their folders from the home directory when they are imported,
so HOME and USERPROFILE point at the scratch folder for the whole test process.
"""
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(tempfile.mkdtemp(prefix="agents-test-"))
os.environ["HOME"] = os.environ["USERPROFILE"] = str(HOME)
CLAUDE = HOME / ".claude"
CMDLOG = CLAUDE / "cmdlog.jsonl"
atexit.register(shutil.rmtree, str(HOME), True)

CLAUDE.mkdir(parents=True)
shutil.copy(ROOT / "claude" / "statusline" / "statusline.py", CLAUDE / "statusline.py")
shutil.copytree(ROOT / "claude" / "hooks", CLAUDE / "hooks")
shutil.copy(ROOT / "claude" / "guardrails.json", CLAUDE / "guardrails.json")
sys.path.insert(0, str(CLAUDE / "hooks"))


def run_hook(name, payload, rules=None):
    """Run ~/.claude/hooks/<name> with a JSON payload on stdin; return (stdout, cmdlog rows written)."""
    if rules is not None:
        (CLAUDE / "guardrails.json").write_text(rules if isinstance(rules, str) else json.dumps(rules), encoding="utf-8")
    CMDLOG.unlink(missing_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(CLAUDE / "hooks" / name)], input=json.dumps(payload),
                       capture_output=True, text=True, env=env, timeout=30)
    rows = [json.loads(l) for l in CMDLOG.read_text(encoding="utf-8").splitlines()] if CMDLOG.exists() else []
    return r.stdout.strip(), rows


def reset_rules():
    shutil.copy(ROOT / "claude" / "guardrails.json", CLAUDE / "guardrails.json")
