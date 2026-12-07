#!/usr/bin/env python3
"""What every agent is doing right now (free: reads Claude Code's local session files, no API call).

  live.py            one screen in the terminal
  live.py --watch    same, refreshed every 10 s (Ctrl-C to stop)
  live.py --json     for the progress page
An agent is "working" when its session file changed in the last ACTIVE_MIN minutes (default 3). Shown for each one:
team run or chat, job, model, running time, its last action, and the helper agents (subagents) it started with theirs.
run.sh writes $LOG_DIR/<lock>/run.json (job, model, trigger, session id) so team runs get their job name.
Commands are never shown, only the short description a tool call carries, and long token-like strings are cut out.
"""
import datetime as dt, glob, json, os, re, sys, time
from urllib.parse import urlparse

if not os.environ.get("LOG_DIR"):   # run by hand: load team.conf through env.sh (for run names)
    import subprocess
    _out = subprocess.run(["bash", "-c", f'. "{os.path.dirname(os.path.abspath(__file__))}/env.sh" >/dev/null 2>&1 && env -0'],
                          capture_output=True, text=True).stdout
    for _item in _out.split("\0"):
        _k, _, _v = _item.partition("=")
        if _k and _k.isidentifier():
            os.environ.setdefault(_k, _v)

PROJ = os.path.expanduser("~/.claude/projects")
ACTIVE = float(os.environ.get("ACTIVE_MIN", "3")) * 60
L = os.environ.get("LOG_DIR", "")
SECRET = re.compile(r"[A-Za-z0-9_\-]{32,}")


def clean(s, n=110):
    s = SECRET.sub("…", " ".join(str(s).split()))
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0] + " …"


def tail_lines(path, size=400_000):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2); end = f.tell(); f.seek(max(0, end - size))
            data = f.read().decode("utf-8", "ignore")
    except OSError:
        return []
    lines = data.split("\n")
    if end > size:
        lines = lines[1:]
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except Exception:
            pass
    return out


def head_record(path):
    """First user message text and first timestamp of a session file."""
    first_ts, text = None, ""
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for i, ln in enumerate(f):
                if i > 60:
                    break
                try:
                    r = json.loads(ln)
                except Exception:
                    continue
                first_ts = first_ts or r.get("timestamp")
                m = r.get("message") or {}
                if r.get("type") == "user" and m.get("role") == "user" and not text:
                    c = m.get("content")
                    text = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                if first_ts and text:
                    break
    except OSError:
        pass
    return first_ts, text


CRED = re.compile(r"\b\w*(PASS|TOKEN|SECRET|KEY|AUTH)\w*=\S+|(Bearer|token|-p)\s+\S+", re.I)
WORDS = {"ssh": "on the server", "scp": "copying to the server", "az": "Azure", "gh": "GitHub", "git": "git",
         "curl": "web request", "python3": "Python", "node": "Node", "npm": "npm", "psql": "database",
         "pg_dump": "database backup", "dig": "DNS lookup", "sleep": "waiting"}


def command_gist(cmd):
    """A short, safe reading of a shell command: its program and, for ssh, the first remote command."""
    cmd = CRED.sub("…", cmd.strip().replace("\n", " ; "))
    parts = [p.strip() for p in re.split(r"&&|;|\|", cmd) if p.strip()]
    for p in parts:
        w = p.split()
        while w and ("=" in w[0] or w[0] == "…") and not w[0].startswith("-"):
            if "=$(" in w[0]:
                w = [w[0].split("=$(", 1)[1]] + w[1:]
                break
            w = w[1:]
        while w and w[0] in ("do", "then", "else", "{", "(", "time", "timeout", "nohup") or (w and w[0].isdigit()):
            w = w[1:]
        if not w or w[0] in ("cd", "sleep", "set", "export", "source", ".", "for", "while", "if", "done", "fi", "echo", "}"):
            continue
        prog = os.path.basename(w[0])
        if prog == "ssh":
            q = re.search(r"['\"](.+)", p)
            inner = re.split(r"&&|;|\|", q.group(1))[0].strip(" '\"") if q else ""
            inner = re.sub(r"^sudo\s+(-\w+\s+)*", "", inner)
            return "on the server: " + inner[:60] if inner else "on the server"
        if prog in ("gh", "git", "az", "npm") and len(w) > 1:
            return f"{WORDS.get(prog, prog)} {w[1]}" + (f" {w[2]}" if len(w) > 2 and not w[2].startswith("-") else "")
        return WORDS.get(prog, prog)
    return "a command"


def describe(name, inp):
    inp = inp or {}
    short = name.split("__")[-1]
    host = lambda u: urlparse(u).netloc or u
    if name == "Bash":
        return "Running: " + (inp.get("description") or command_gist(inp.get("command", "")))
    if name in ("Read", "NotebookRead"):
        return "Reading " + os.path.basename(inp.get("file_path", ""))
    if name in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        return ("Writing " if name == "Write" else "Editing ") + os.path.basename(inp.get("file_path", inp.get("notebook_path", "")))
    if name in ("Grep", "Glob"):
        return "Searching files"
    if name in ("Agent", "Task"):
        return "Started helper: " + (inp.get("description") or inp.get("subagent_type") or "")
    if name == "WebSearch":
        return "Web search: " + inp.get("query", "")
    if name == "WebFetch":
        return "Reading web page " + host(inp.get("url", ""))
    if "playwright" in name or "Claude_Browser" in name or "claude-in-chrome" in name:
        if short.endswith("navigate"):
            return "Browser: opening " + host(inp.get("url", ""))
        what = inp.get("element") or inp.get("action_summary") or ""
        return "Browser: " + short.replace("browser_", "").replace("_", " ") + (f" ({what})" if what else "")
    if "slack" in name:
        return "Slack: " + short.replace("slack_", "").replace("_", " ")
    if "Zoho" in name or "zoho" in name:
        return "Email (Zoho): " + (inp.get("toolName") or short)
    if name in ("ToolSearch", "TodoWrite") or name.startswith("mcp__ccd_"):
        return ""
    return short.replace("_", " ")


def last_action(records):
    """(text, model, last timestamp) from the newest records of a session."""
    model, ts = "", None
    for r in reversed(records):
        ts = ts or r.get("timestamp")
        m = r.get("message") or {}
        if m.get("role") != "assistant":
            continue
        model = model or m.get("model", "")
        for c in reversed(m.get("content") or []):
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use":
                d = describe(c.get("name", ""), c.get("input"))
                if d:
                    return clean(d), model, ts
            if c.get("type") == "text" and c.get("text", "").strip():
                return clean("Says: " + c["text"].strip().split("\n")[0]), model, ts
    return "Thinking", model, ts


try:
    from zoneinfo import ZoneInfo
    _TZ = ZoneInfo(os.environ["TEAM_TZ"]) if os.environ.get("TEAM_TZ") else None   # None = this Mac's time
except Exception:
    _TZ = None


def steps(records, n=8):
    """The newest n actions of a session, newest first: [{"t": "HH:MM", "what": text}]."""
    out = []
    for r in reversed(records):
        m = r.get("message") or {}
        if m.get("role") != "assistant":
            continue
        t = ts_epoch(r.get("timestamp") or "")
        hhmm = dt.datetime.fromtimestamp(t, _TZ).strftime("%H:%M") if t else ""
        for c in reversed(m.get("content") or []):
            if not isinstance(c, dict):
                continue
            d = ""
            if c.get("type") == "tool_use":
                d = describe(c.get("name", ""), c.get("input"))
            elif c.get("type") == "text" and c.get("text", "").strip():
                d = "Says: " + c["text"].strip().split("\n")[0]
            if d:
                out.append({"t": hhmm, "what": clean(d, 140)})
                if len(out) >= n:
                    return out
    return out


JOB_LABELS = {"lead": "Lead", "build": "Build lane", "inbox": "Inbox check", "morning": "Morning report",
              "migrate": "Migration"}
ROLE_LABELS = {"sales": "Sales", "seo": "SEO", "builder": "Builder", "maintenance": "Maintenance",
               "research": "Research", "buyer-reply": "Buyer reply", "general-purpose": "Helper", "Explore": "Explorer",
               "Plan": "Planner"}


def job_label(job):
    """Display name of a run: JOB_LABEL_<job> in team.conf, else a built-in name, else the job name."""
    return os.environ.get(f"JOB_LABEL_{job}") or JOB_LABELS.get(job) or job.replace("-", " ").replace("_", " ").title()


def guess_job(trigger, model):
    t = trigger.lower()
    if "build lane" in t:
        return "build"
    if t.startswith("work") or "lead" in t:
        return "lead"
    if "haiku" in model and t.startswith("scheduled"):
        return "inbox"
    return ""


def run_info():
    """session id -> run.json written by run.sh (in its lock folder while it runs, and in LOG_DIR/sessions)."""
    info = {}
    for f in (glob.glob(os.path.join(L, "lock*", "run.json")) + glob.glob(os.path.join(L, "sessions", "*.json"))) if L else []:
        try:
            r = json.load(open(f)); info[r["session"]] = r
        except Exception:
            pass
    return info


def mins(sec):
    sec = max(0, int(sec))
    return f"{sec // 3600} h {sec % 3600 // 60} min" if sec >= 3600 else f"{sec // 60} min"


def ts_epoch(ts):
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def agents():
    now = time.time()
    runs = run_info()
    locked = set()   # runs that hold a lock right now: shown even while they only wait for their helpers
    for lf in (glob.glob(os.path.join(L, "lock*", "run.json")) if L else []):
        try:
            locked.add(json.load(open(lf))["session"])
        except Exception:
            pass
    out = []
    for f in glob.glob(os.path.join(PROJ, "*", "*.jsonl")):
        sid = os.path.basename(f)[:-6]
        try:
            if now - os.stat(f).st_mtime > ACTIVE and sid not in locked and not any(
                    now - os.stat(x).st_mtime <= ACTIVE
                    for x in glob.glob(os.path.join(os.path.dirname(f), sid, "subagents", "*.jsonl"))):
                continue
        except OSError:
            continue
        first_ts, first_text = head_record(f)
        recs = tail_lines(f)
        act, model, last_ts = last_action(recs)
        run = runs.get(sid)
        if run:
            kind, name, why = "run", job_label(run.get("job", "run")), run.get("trigger", "")
            start = run.get("started") or ts_epoch(first_ts)
        elif "\nTRIGGER: " in first_text or first_text.startswith("TRIGGER: "):
            why = first_text.split("TRIGGER: ", 1)[1].split("\n")[0]
            job = guess_job(why, model)
            kind, name = "run", job_label(job) if job else "Team run"
            start = ts_epoch(first_ts)
        else:
            proj = os.path.basename(os.path.dirname(f)).strip("-").split("-")
            desktop = any(r.get("entrypoint") == "claude-desktop" for r in recs[-50:])
            kind, name = "chat", "Chat" if desktop else "One-off run"
            why = "in " + (proj[-1] if proj else "?")
            start = ts_epoch(first_ts)
        helpers = []
        for meta in glob.glob(os.path.join(os.path.dirname(f), sid, "subagents", "*.meta.json")):
            j = meta[:-10] + ".jsonl"
            try:
                m = json.load(open(meta))
                age = now - os.stat(j).st_mtime
                if age > (1800 if m.get("finished") else ACTIVE):   # finished helpers stay listed 30 min
                    continue
            except Exception:
                continue
            h_first, _ = head_record(j)
            h_recs = tail_lines(j, 150_000)
            h_act, h_model, _ = last_action(h_recs)
            role = m.get("agentType", "helper").split(":")[-1]
            helpers.append({"role": role, "label": ROLE_LABELS.get(role, role.replace("-", " ").title()), "task": clean(m.get("description", ""), 70),
                            "doing": h_act, "model": h_model.replace("claude-", ""),
                            "for": mins(now - (ts_epoch(h_first) or now)), "done": bool(m.get("finished")),
                            "steps": steps(h_recs, 6)})
        out.append({"kind": kind, "name": name, "why": clean(why, 120), "model": model.replace("claude-", ""),
                    "for": mins(now - (start or now)), "doing": act,
                    "idle": int(now - (ts_epoch(last_ts) or now)), "helpers": helpers, "steps": steps(recs, 8)})
    out.sort(key=lambda a: (a["kind"] != "run", a["name"]))
    return out


def summary(ags):
    runs = sum(a["kind"] == "run" for a in ags); chats = len(ags) - runs
    helpers = sum(not h["done"] for a in ags for h in a["helpers"])
    return f"{runs + helpers + chats} working: {runs} team run{'s' * (runs != 1)}, {helpers} helper{'s' * (helpers != 1)}, {chats} chat{'s' * (chats != 1)}"


def text():
    ags = agents()
    lines = [f"Now ({dt.datetime.now():%H:%M:%S}) · {summary(ags)}"]
    for a in ags:
        lines.append(f"\n● {a['name']} [{a['model']}]" + (f" · {a['for']}" if a["kind"] == "run" else "") + (f" · {a['why']}" if a["why"] else ""))
        lines.append(f"    now: {a['doing']}")
        for h in a["helpers"]:
            lines.append(f"    └ {h['label']} [{h['model']}] · {'done' if h['done'] else h['for']} · {h['task']}\n        now: {h['doing']}")
    if not ags:
        lines.append("Nobody is working right now.")
    return "\n".join(lines)


if __name__ == "__main__":
    if "--json" in sys.argv:
        a = agents(); print(json.dumps({"summary": summary(a), "agents": a}))
    elif "--watch" in sys.argv:
        try:
            while True:
                print("\033[2J\033[H" + text(), flush=True); time.sleep(10)
        except KeyboardInterrupt:
            pass
    else:
        print(text())
