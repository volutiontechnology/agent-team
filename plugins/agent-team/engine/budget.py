#!/usr/bin/env python3
"""Weekly usage pacing for the agent team (free: reads Claude Code's local session records, no API call).

The weekly Claude pool must last all 7 days (reset time: anchor_utc in BUDGET.json). This script adds up what every Claude Code
session on this Mac used since the reset (Desk chat, team runs, subagents), in price-weighted "units":
  (input + 1.25 x cache-write + 0.1 x cache-read + 5 x output) x model weight (Opus/Fable 5, Sonnet 3, Haiku 1)
and decides whether a work-mode run may start. Two ways to say yes:
  1. pace: usage is under an even line from 0% to max_pct over the week (+ lead), or
  2. burn rate: usage is above the line, but at the speed of the last RATE_HOURS (all Claude use on this Mac: chats
     and team runs) the pool still lasts to the reset with `reserve` to spare. Team runs are cheap; expensive chats
     early in the week should not stop cheap work for days, and a busy chat right now still pauses the team.

  budget.py check              exit 0 = under pace (a work run may start), 1 = at/over pace
  budget.py status             one line for people; --json for the dashboard
  budget.py calibrate <pct>    the app's "Weekly · all models" percent right now -> sets the week's capacity
Settings: $AGENT_TEAM_DIR/BUDGET.json (capacity_units, anchor_utc, lead, max_pct, reserve, rate_hours); cache in $LOG_DIR.
"""
import datetime as dt, glob, json, os, subprocess, sys, time

if not os.environ.get("AGENT_TEAM_DIR"):   # run by hand: load team.conf through env.sh
    _out = subprocess.run(["bash", "-c", f'. "{os.path.dirname(os.path.abspath(__file__))}/env.sh" >/dev/null && env -0'],
                          capture_output=True, text=True).stdout
    for _item in _out.split("\0"):
        _k, _, _v = _item.partition("=")
        if _k and _k.isidentifier():
            os.environ.setdefault(_k, _v)

TD = os.environ.get("AGENT_TEAM_DIR") or os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(TD, "BUDGET.json")
CACHE = os.path.join(os.environ.get("LOG_DIR") or os.path.join(TD, "logs"), "budget-cache.json")
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(os.environ.get("TEAM_TZ", "UTC"))
except Exception:
    TZ = dt.timezone.utc
PROJ = os.path.expanduser("~/.claude/projects")
WEEK = 7 * 86400


def cfg():
    return json.load(open(CFG))


def window(c, now=None):
    now = now or time.time()
    a = dt.datetime.fromisoformat(c["anchor_utc"].replace("Z", "+00:00")).timestamp()
    start = a + ((now - a) // WEEK) * WEEK
    return start, start + WEEK


def weight(model):
    m = model or ""
    return 5 if ("opus" in m or "fable" in m) else 1 if "haiku" in m else 3


def used_units(start):
    try:
        cache = json.load(open(CACHE))
    except Exception:
        cache = {}
    if cache.get("start") != start or cache.get("v") != 2:
        cache = {"start": start, "v": 2, "files": {}, "recent": []}
    files = cache["files"]
    cut = time.time() - 24 * 3600
    recent = [x for x in cache.get("recent", []) if x[0] >= cut]   # [epoch, units] of the last 24 h
    total = 0.0
    for f in glob.glob(os.path.join(PROJ, "**", "*.jsonl"), recursive=True):
        try:
            st = os.stat(f)
        except OSError:
            continue
        if st.st_mtime < start:
            continue
        ent = files.get(f, {"off": 0, "units": 0.0, "ids": []})
        if st.st_size < ent["off"]:
            ent = {"off": 0, "units": 0.0, "ids": []}
        if st.st_size > ent["off"]:
            ids = set(ent["ids"])
            with open(f, "rb") as fh:
                fh.seek(ent["off"])
                for raw in fh:
                    if not raw.endswith(b"\n"):
                        break  # half-written line: read it next time
                    ent["off"] += len(raw)
                    if b'"usage"' not in raw:
                        continue
                    try:
                        r = json.loads(raw)
                    except Exception:
                        continue
                    m = r.get("message") or {}
                    u, ts, mid = m.get("usage"), r.get("timestamp"), m.get("id")
                    if not u or not ts or mid in ids:
                        continue
                    ids.add(mid)
                    t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
                    if t < start:
                        continue
                    units = (u.get("input_tokens", 0) + 1.25 * u.get("cache_creation_input_tokens", 0)
                             + 0.1 * u.get("cache_read_input_tokens", 0) + 5 * u.get("output_tokens", 0)) \
                        * weight(m.get("model"))
                    ent["units"] += units
                    if t >= cut:
                        recent.append([round(t), round(units)])
            ent["ids"] = list(ids)[-3000:]
        files[f] = ent
        total += ent["units"]
    cache["recent"] = recent
    tmp = f"{CACHE}.{os.getpid()}.tmp"   # unique: two checks may run at the same moment
    json.dump(cache, open(tmp, "w"))
    os.replace(tmp, CACHE)
    return total, recent


def state():
    c = cfg()
    now = time.time()
    start, end = window(c, now)
    used, recent = used_units(start)
    cap = c["capacity_units"]
    pct = used / cap
    elapsed = (now - start) / WEEK
    top = c.get("max_pct", 0.95)
    pace = min(top, elapsed * top + c.get("lead", 0.02))
    rh = float(c.get("rate_hours", 6))
    rate = sum(u for t, u in recent if t >= now - rh * 3600) / rh / cap          # share of the pool per hour
    hours_left = max(0.0, (end - now) / 3600)
    limit = top - c.get("reserve", 0.05)
    projected = pct + rate * hours_left
    by_pace, by_rate = pct < pace, pct < limit and projected <= limit
    return {"pct": round(pct * 100, 1), "pace": round(pace * 100, 1), "elapsed": round(elapsed * 100, 1),
            "ok": by_pace or by_rate, "why": "pace" if by_pace else "burn rate" if by_rate else "wait",
            "rate_per_hour": round(rate * 100, 3), "projected": round(projected * 100, 1),
            "limit": round(limit * 100, 1), "hours_left": round(hours_left, 1),
            "used_units": round(used), "capacity_units": cap,
            "resets": dt.datetime.fromtimestamp(end, TZ).strftime("%a %d %b %H:%M"),
            "calibrated": c.get("calibrated", "")}


def RATE_TXT(s):
    return f"burn {s['rate_per_hour']}%/h -> {s['projected']}% at reset (limit {s['limit']}%)"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "calibrate":
        pct = float(sys.argv[2]) / 100
        c = cfg()
        start, _ = window(c)
        c["capacity_units"] = round(used_units(start)[0] / pct)
        c["calibrated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ") + f" at {pct * 100:.0f}%"
        json.dump(c, open(CFG, "w"), indent=2)
        print("capacity_units", c["capacity_units"]); return
    s = state()
    if cmd == "check":
        print(f"week {s['pct']}% used, pace line {s['pace']}%, last {RATE_TXT(s)}: {'work (' + s['why'] + ')' if s['ok'] else 'wait'}")
        sys.exit(0 if s["ok"] else 1)
    if "--json" in sys.argv:
        print(json.dumps(s)); return
    state_txt = {"pace": "under pace: work runs on", "burn rate": "over the line but the current burn rate lasts "
                 "to the reset: work runs on", "wait": "work runs wait"}[s["why"]]
    print(f"Week: {s['pct']}% used of the pool, pace line {s['pace']}% ({s['elapsed']}% of the week gone), "
          f"{RATE_TXT(s)}; {state_txt}; resets {s['resets']}")


if __name__ == "__main__":
    main()
