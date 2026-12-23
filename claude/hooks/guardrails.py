#!/usr/bin/env python3
"""PreToolUse guardrail: regex rules in ~/.claude/guardrails.json.

A matching rule answers deny (Claude must ask you in chat) or ask (permission
prompt). Silent on no match. Every decision is also logged to cmdlog.jsonl.
"""

import json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

RULES = os.path.join(os.path.expanduser("~"), ".claude", "guardrails.json")


def log_error(what, err, d=None):
    """One cmdlog row 'guardrail-error' (never the command text). The hook still allows, but no longer silently."""
    d = d or {}
    row = {"ts": time.time(), "sess": (d.get("session_id") or "")[:8], "cwd": d.get("cwd") or "",
           "tool": d.get("tool_name") or "", "event": "guardrail-error", "rule": what,
           "cmd": f"guardrail-error: {what}", "err": f"{type(err).__name__}: {err}"[:200], "ok": False}
    try:
        with open(os.path.join(os.path.dirname(RULES), "cmdlog.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


try:
    import cchooks as H  # noqa: E402
except Exception as e:  # for example a half-written cchooks.py
    H = None
    IMPORT_ERROR = e


SEPARATORS = re.compile(r";|&&|\|\||\||[\r\n]")


def segment_at(text, pos):
    """The part of a command line (between ; | && or a line break) that contains position pos."""
    start = max([m.end() for m in SEPARATORS.finditer(text, 0, pos)] or [0])
    m = SEPARATORS.search(text, pos)
    return text[start:m.start() if m else len(text)]


def check_fires(check):
    """Optional live probe: the rule fires only when the command's exit code
    equals deny_if_exit (default 0)."""
    cmd = (check or {}).get("cmd")
    if not cmd:
        return True
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True,
                           timeout=float(check.get("timeout", 5)))
        return r.returncode == int(check.get("deny_if_exit", 0))
    except Exception:
        return bool(check.get("fire_on_error", False))


def main():
    if H is None:
        log_error("import", IMPORT_ERROR)
        return
    d = H.read_input()
    tool = d.get("tool_name") or ""
    inp = d.get("tool_input") or {}
    cwd = d.get("cwd") or ""
    subj = H.subject_of(tool, inp)
    cfg = H.load_json(RULES, None)
    if not isinstance(cfg, dict):
        if os.path.exists(RULES):
            log_error("rules-file", ValueError("guardrails.json is not a JSON object"), d)
        cfg = {}
    # fastsh calls count as shell calls: a rule written for Bash or PowerShell
    # applies to them too, and the cwd they name is checked next to the session's.
    fast = H.is_fastsh(tool)
    where = "\n".join([cwd] + H.fastsh_cwds(inp)) if fast else cwd
    for rule in cfg.get("rules") or []:
        try:
            if not rule.get("enabled", True):
                continue
            tools = rule.get("tools") or "*"
            if tools != "*" and tool not in tools and not (
                    fast and any(t in H.SHELL_TOOLS for t in tools)):
                continue
            hits = list(re.finditer(rule.get("pattern") or "(?!)", subj, re.I | re.S))
            if not hits:
                continue
            unl = rule.get("unless")  # tested on the matched command only, not on the rest of the line or the cwd
            if unl and all(re.search(unl, segment_at(subj, h.start()), re.I | re.S) for h in hits):
                continue
            cw = rule.get("cwd")
            if cw and not re.search(cw, where, re.I):
                continue
        except Exception as e:  # a broken rule must not switch off the others
            log_error(str(rule.get("name", "rule")) if isinstance(rule, dict) else "rule", e, d)
            continue
        if rule.get("check") and not check_fires(rule["check"]):
            continue
        action = rule.get("action") or cfg.get("default_action") or "deny"
        if action not in ("deny", "ask"):
            action = "deny"
        name = rule.get("name", "rule")
        reason = f"[guardrail:{name}] {rule.get('reason', 'blocked by guardrail')}"
        if action == "deny":
            reason += (" Do not retry or work around this; ask the user in chat "
                       "and wait for an explicit go-ahead.")
        H.append_jsonl(H.CMDLOG, {
            "ts": time.time(), "sess": (d.get("session_id") or "")[:8], "cwd": cwd,
            "tool": tool, "cmd": H.redact(subj)[:500], "event": "guardrail",
            "rule": name, "decision": action, "ok": False})
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": action,
            "permissionDecisionReason": reason}}))
        return


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log_error("main", e)
