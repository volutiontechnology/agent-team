#!/usr/bin/env python3
"""Weekly usage pacing for the agent team (free: reads Claude Code's local session records, no API call).

The weekly Claude pool must last all 7 days (reset time: anchor_utc in BUDGET.json). This script adds up what every Claude Code
session on this Mac used since the reset (Desk chat, team runs, subagents), in price-weighted "units":
  (input + 1.25 x cache-write + 0.1 x cache-read + 5 x output) x model weight (Opus/Fable 5, Sonnet 3, Haiku 1)
and compares it with an even pace line. Work-mode runs start only while usage is under the line.

  budget.py check              exit 0 = under pace (a work run may start), 1 = at/over pace
  budget.py status             one line for people; --json for the dashboard
  budget.py calibrate <pct>    the app's "Weekly · all models" percent right now -> sets the week's capacity
Settings: $AGENT_TEAM_DIR/BUDGET.json (capacity_units, anchor_utc, lead, max_pct); cache in $LOG_DIR.
"""
import datetime as dt, glob, json, os, sys, time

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
    if cache.get("start") != start:
        cache = {"start": start, "files": {}}
    files = cache["files"]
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
                    if dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() < start:
                        continue
                    ent["units"] += (u.get("input_tokens", 0) + 1.25 * u.get("cache_creation_input_tokens", 0)
                                     + 0.1 * u.get("cache_read_input_tokens", 0) + 5 * u.get("output_tokens", 0)) \
                        * weight(m.get("model"))
            ent["ids"] = list(ids)[-3000:]
        files[f] = ent
        total += ent["units"]
    tmp = CACHE + ".tmp"
    json.dump(cache, open(tmp, "w"))
    os.replace(tmp, CACHE)
    return total


def state():
    c = cfg()
    now = time.time()
    start, end = window(c, now)
    used = used_units(start)
    pct = used / c["capacity_units"]
    elapsed = (now - start) / WEEK
    pace = min(c.get("max_pct", 0.95), elapsed * c.get("max_pct", 0.95) + c.get("lead", 0.02))
    return {"pct": round(pct * 100, 1), "pace": round(pace * 100, 1), "elapsed": round(elapsed * 100, 1),
            "ok": pct < pace, "used_units": round(used), "capacity_units": c["capacity_units"],
            "resets": dt.datetime.fromtimestamp(end, TZ).strftime("%a %d %b %H:%M")}


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "calibrate":
        pct = float(sys.argv[2]) / 100
        c = cfg()
        start, _ = window(c)
        c["capacity_units"] = round(used_units(start) / pct)
        c["calibrated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ") + f" at {pct * 100:.0f}%"
        json.dump(c, open(CFG, "w"), indent=2)
        print("capacity_units", c["capacity_units"]); return
    s = state()
    if cmd == "check":
        print(f"week {s['pct']}% used, pace line {s['pace']}%: {'work' if s['ok'] else 'wait'}")
        sys.exit(0 if s["ok"] else 1)
    if "--json" in sys.argv:
        print(json.dumps(s)); return
    print(f"Week: {s['pct']}% used of the pool, pace line {s['pace']}% ({s['elapsed']}% of the week gone), "
          f"{'under pace: work runs on' if s['ok'] else 'at pace: work runs wait'}; resets {s['resets']}")


if __name__ == "__main__":
    main()
