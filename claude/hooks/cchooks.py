#!/usr/bin/env python3
"""Shared bits for the Python hooks in ~/.claude/hooks.

Every hook: reads one JSON object on stdin, never raises (a hook bug must
not block Claude), and reuses statusline.py for transcript math.
"""

import json, os, re, sys, time

CLAUDE_DIR = os.path.join(os.path.expanduser("~"), ".claude")
HOOKS_DIR = os.path.join(CLAUDE_DIR, "hooks")
STATE_DIR = os.path.join(CLAUDE_DIR, "state")
CMDLOG = os.path.join(CLAUDE_DIR, "cmdlog.jsonl")
LEDGER = os.path.join(CLAUDE_DIR, "ledger.jsonl")

sys.path.insert(0, CLAUDE_DIR)

# statusline used to be imported here for every hook. Its own imports
# (urllib.request above all) cost about 45 ms, and guardrails.py and audit.py,
# which run on every tool call, never touch it. H.sl now loads it on first use.
# The utf-8 switch it did as a side effect is kept here.
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def __getattr__(name):
    if name == "sl":
        import statusline
        globals()["sl"] = statusline
        return statusline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SHELL_TOOLS = ("Bash", "PowerShell")
# fastsh (MCP server "fastsh": run, run_batch, session) is a second shell, so the
# guardrail rules and the audit log treat its commands like Bash/PowerShell ones.
FASTSH_PREFIX = "mcp__fastsh__"


def is_fastsh(tool):
    return str(tool or "").startswith(FASTSH_PREFIX)


def _fastsh_jobs(inp):
    jobs = inp.get("jobs") if isinstance(inp, dict) else None
    return [j for j in jobs if isinstance(j, dict)] if isinstance(jobs, list) else []


def fastsh_commands(inp):
    """Every command string in one fastsh call (cmd, input, cmds[], jobs[].cmd)."""
    if not isinstance(inp, dict):
        return []
    cmds = inp.get("cmds")
    out = [inp.get("cmd"), inp.get("input")]
    out += cmds if isinstance(cmds, list) else []
    out += [j.get("cmd") for j in _fastsh_jobs(inp)]
    return [c for c in out if isinstance(c, str) and c]


def fastsh_cwds(inp):
    """The working directories named in one fastsh call (top level and per job)."""
    if not isinstance(inp, dict):
        return []
    out = [inp.get("cwd")] + [j.get("cwd") for j in _fastsh_jobs(inp)]
    return [c for c in out if isinstance(c, str) and c]


def read_input():
    """The hook payload (empty dict on any problem)."""
    try:
        raw = sys.stdin.read()
        return json.loads(raw) if raw and raw.strip() else {}
    except Exception:
        return {}


def subject_of(tool, inp):
    """The one string a rule or log line is about: the command, the file path,
    or the whole input as JSON."""
    if not isinstance(inp, dict):
        return str(inp or "")
    if tool in SHELL_TOOLS:
        return str(inp.get("command") or "")
    if is_fastsh(tool):
        cmds = fastsh_commands(inp)
        if cmds:
            # " ;" between batch entries so a rule's [^|;&]* cannot span two commands
            return " ;\n".join(cmds)
    if tool in FILE_TOOLS or tool == "Read":
        return str(inp.get("file_path") or inp.get("notebook_path") or "")
    try:
        return json.dumps(inp, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(inp)


# Token shapes that must not reach the local logs (the same shapes tools/scan.py looks for).
SECRET_RES = [re.compile(p) for p in (
    r"\bgh[pousr]_[A-Za-z0-9]{20,}", r"\bgithub_pat_[A-Za-z0-9_]{20,}", r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}",
    r"\bxox[bpa]-[A-Za-z0-9-]{10,}", r"\bAKIA[0-9A-Z]{16}\b",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
    r"discord(?:app)?\.com/api/webhooks/\d+/[\w-]+", r"(?i)ntfy\.sh/[A-Za-z0-9_-]{6,}",
    r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/-]{24,}",
    r"(?i)(\b(?:password|passwd|secret|token|api[_-]?key)\s*[=:]\s*['\"]?)[^'\"\s]{12,}")]


def redact(text):
    """text with token shapes replaced by [redacted]; used before anything is written to a log."""
    text = str(text or "")
    for rx in SECRET_RES:
        text = rx.sub(lambda m: (m.group(1) if rx.groups else "") + "[redacted]", text)
    return text


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def append_jsonl(path, row):
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)  # new logs: owner only
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def read_jsonl(path):
    out = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def cooldown_ok(name, secs):
    """True (and stamps) when `name` last fired more than `secs` ago."""
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        p = os.path.join(STATE_DIR, f"{name}.stamp")
        try:
            if time.time() - os.path.getmtime(p) < secs:
                return False
        except OSError:
            pass
        with open(p, "w") as f:
            f.write(str(time.time()))
        return True
    except OSError:
        return True


def sidecar_path(transcript_path):
    import tempfile
    sess = os.path.splitext(os.path.basename(transcript_path or ""))[0]
    return os.path.join(tempfile.gettempdir(), f"clstatus-{sess}.json")


def iter_records(path, offset=0):
    """Yield parsed transcript records from a byte offset."""
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            for raw in f:
                if b'"timestamp"' not in raw:
                    continue
                try:
                    yield json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
    except OSError:
        return


def prompt_text(content):
    """Plain text of a user message content (str or block list); '' for tool results."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return ""
        return "\n".join(b.get("text") or "" for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


INJECTED_PREFIXES = ("<system-reminder", "<local-command", "<command-name",
                     "<task-notification", "<command-message", "<user-prompt-submit-hook",
                     "[Request interrupted")


def is_real_prompt(rec):
    """A user record typed by the person (not tool results, meta, summaries, injected)."""
    if rec.get("type") != "user" or rec.get("isMeta") or rec.get("isCompactSummary"):
        return False
    txt = prompt_text((rec.get("message") or {}).get("content")).strip()
    if not txt:
        return False
    return not txt.startswith(INJECTED_PREFIXES)
