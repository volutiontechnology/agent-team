#!/usr/bin/env python3
"""agent-team progress page: one static, phone-friendly HTML page (free: one `gh` call, no Claude).

  python3 dashboard.py            build $LOG_DIR/dashboard.html, then run DASH_PUBLISH <file> if set
  python3 dashboard.py --local    build only
Settings (team.conf, exported by env.sh or read here): TEAM_NAME, TEAM_TZ, REPO, OWNER_LABEL, BOARD_URL, WORK_LOG,
DEADLINES_FILE (markdown table rows "| YYYY-MM-DD | what | issue |"), DASH_EXTRA (a Python file with optional
CSS, business_card(now), products_card(worklog_rows, now), or page(parts) for a whole layout of its own), DASH_PUBLISH (command that publishes the page), DASH_REFRESH (seconds the page waits before reloading, default 300;
match it to how often the clock runs the dashboard). The "Now working" card comes from live.py.
"""
import datetime as dt, html, json, os, re, secrets, subprocess, sys, time
import importlib.util


def conf():
    """Values from team.conf when not exported (e.g. run by hand)."""
    if os.environ.get("AGENT_TEAM_DIR"):
        return
    path = os.environ.get("AGENT_TEAM_CONF", os.path.expanduser("~/.config/agent-team/team.conf"))
    out = subprocess.run(["bash", "-c", f'. "{os.path.dirname(os.path.abspath(__file__))}/env.sh" >/dev/null && env -0'],
                         capture_output=True, text=True).stdout
    for item in out.split("\0"):
        k, _, v = item.partition("=")
        if k and k.isidentifier():
            os.environ.setdefault(k, v)


conf()
ENV = os.environ.get


class _NoExtra:
    CSS = ""
    @staticmethod
    def business_card(now): return ""
    @staticmethod
    def products_card(rows, now): return ""


dash_extra = _NoExtra
if ENV("DASH_EXTRA") and os.path.exists(ENV("DASH_EXTRA")):
    _spec = importlib.util.spec_from_file_location("dash_extra", ENV("DASH_EXTRA"))
    dash_extra = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(dash_extra)
from collections import Counter, defaultdict

TD = ENV("AGENT_TEAM_DIR", "")
L = ENV("LOG_DIR") or os.path.join(TD, "logs")
try:
    from zoneinfo import ZoneInfo
    PKT = ZoneInfo(ENV("TEAM_TZ", "UTC"))
except Exception:
    PKT = dt.timezone.utc
REPO = ENV("REPO", "")
OWNER = ENV("OWNER_LABEL", "waiting-on-owner")
TEAMS = {  # work-log name -> (label shown, colour)
    "sales": ("Sales", "#2a9d8f"), "maintenance": ("Maintenance", "#e76f51"),
    "implementation": ("Builder", "#457b9d"), "builder": ("Builder", "#457b9d"),
    "seo": ("SEO", "#8a5cf6"), "rnd": ("Research", "#e9a23b"), "research": ("Research", "#e9a23b"),
    "desk": ("Desk", "#6c757d"), "lead": ("Lead", "#6c757d"),
}
e = html.escape


def read(p, default=""):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def team(name):
    return TEAMS.get(name.strip().lower(), (name.strip().title() or "Other", "#999"))


def worklog(days=7):
    now = dt.datetime.now(PKT)
    start = (now - dt.timedelta(days=days - 1)).date()
    rows = []
    for line in read(ENV("WORK_LOG", "")).splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d) \| ([^|]+) \| (.+?)(?: \| ([^|]*))?$", line)
        if m and dt.date.fromisoformat(m[1]) >= start:
            rows.append({"day": m[1], "time": m[2], "team": m[3].strip(), "text": m[4].strip()})
    return rows


ASK_RE = re.compile(r"(?im)(?:^|[.!?)]\s+)[\s>*_-]*needs you:[\s*_]*(.+?)[\s*_]*(?:<!--.*)?$")
# "Needs you: nothing" (or none / n/a / -) clears the item: the owner has nothing to do on that issue now.
NOTHING_RE = re.compile(r"(?i)^(nothing|none|n/?a|-)\b")


def owner_asks():
    """{issue number: the action the owner must take}. The team writes it as a line 'Needs you: <one action>' in the
    issue body or a comment; the newest such line wins. Issues without one show their title, marked so the team
    writes the line (the title says what the task is, not what the owner has to do)."""
    try:
        out = subprocess.run(["gh", "issue", "list", "-R", REPO, "--state", "open", "-l", OWNER, "--limit", "50",
                              "--json", "number,body,comments"], capture_output=True, text=True, timeout=60)
        asks = {}
        for i in json.loads(out.stdout):
            texts = [i.get("body") or ""] + [c.get("body") or "" for c in i.get("comments") or []]
            for t in reversed(texts):
                m = ASK_RE.findall(t)
                if m:
                    asks[i["number"]] = m[-1].strip()[:200]
                    break
        json.dump(asks, open(os.path.join(L, "dashboard-asks.json"), "w"))
        return asks
    except Exception:
        try:
            return {int(k): v for k, v in json.load(open(os.path.join(L, "dashboard-asks.json"))).items()}
        except Exception:
            return {}


def issues():
    try:
        out = subprocess.run(["gh", "issue", "list", "-R", REPO, "--state", "open", "--limit", "200",
                              "--json", "number,title,labels,updatedAt"], capture_output=True, text=True, timeout=60)
        data = json.loads(out.stdout)
        json.dump(data, open(os.path.join(L, "dashboard-issues.json"), "w"))
        return data
    except Exception:
        try:
            return json.load(open(os.path.join(L, "dashboard-issues.json")))
        except Exception:
            return []


def runs(day):
    out = []
    for line in read(os.path.join(L, f"runs-{day}.txt")).splitlines():
        m = re.match(r"\d{4}-\d\d-\d\d (\d\d:\d\d) (\w+) (\w+) \| (.*)", line)
        if m:
            out.append({"time": m[1], "job": m[2], "model": m[3], "why": m[4]})
    return out


def deadlines(days=30):
    today = dt.datetime.now(PKT).date()
    out = []
    for line in read(ENV("DEADLINES_FILE", "")).splitlines():
        m = re.match(r"\| (\d{4}-\d\d-\d\d) \| (.+?) \| (.*?) \|", line)
        if m:
            d = dt.date.fromisoformat(m[1])
            if (d - today).days <= days:
                out.append((d, (d - today).days, m[2], m[3]))
    return sorted(out)


def inline(raw):
    s = e(raw.strip())
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return re.sub(r"#(\d+)\b", rf'<a href="https://github.com/{REPO}/issues/\1">#\1</a>', s)


def md(text):
    """Very small markdown for the lead's report: **bold**, `code`, '- ' bullets."""
    out, items = [], []
    def flush():
        if items:
            out.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"); items.clear()
    for raw in text.strip().splitlines():
        s = inline(raw)
        if s.startswith("- "):
            items.append(s[2:])
        else:
            flush()
            if s:
                out.append(f"<p>{s}</p>")
    flush()
    return "".join(out)


def issue_link(n, t):
    return f'<a href="https://github.com/{REPO}/issues/{n}">#{n}</a> {e(t)}'


def budget_card(b):
    if not b:
        return ""
    col = "#2a9d8f" if b["ok"] else "#e9a23b"
    mode = "Working non-stop" if b["ok"] else "Waiting: the week is ahead of pace"
    return (f'<div class="card"><h2>Weekly Claude pool</h2><div class="meter"><div style="width:{min(b["pct"],100)}%;background:{col}"></div>'
            f'<span class="mark" style="left:{min(b["pace"],100)}%"></span></div>'
            f'<p><b>{b["pct"]}%</b> used · pace line {b["pace"]}% · <b style="color:{col}">{mode}</b> · resets {e(b["resets"])}</p>'
            f'{calib_note(b.get("calibrated", ""))}</div>')


def calib_note(cal):
    """The percent is an estimate from this machine's session logs, scaled to the app's real number at the last
    calibration (budget.py calibrate <app %>). Use elsewhere (phone, web, other machines) is not in the logs, so it
    drifts: say when it was last matched and flag it after a day."""
    try:
        t = dt.datetime.strptime(cal.split(" at ")[0], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
        age = (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600
        when = t.astimezone().strftime("%d %b %H:%M")
        at = cal.split(" at ")[1] if " at " in cal else "?"
        warn = ' <b style="color:#e9a23b">old: may be off, match it to the app again</b>' if age > 24 else ""
        return f'<p class="muted small">Estimate from this Mac\'s logs, last matched to the app\'s weekly number {when} ({at}).{warn}</p>'
    except Exception:
        return '<p class="muted small">Estimate from this Mac\'s logs; not yet matched to the app\'s weekly number.</p>'


SHORT = {"Maintenance": "Maint.", "Buyer reply": "Buyer"}
ROLE_COLOURS = {"sales": "#2a9d8f", "seo": "#8a5cf6", "builder": "#457b9d", "maintenance": "#e76f51",
                "research": "#e9a23b", "buyer-reply": "#d62f6f"}


def agent_map(agents):
    """The team as a picture: one row per run (big circle) with its helpers (small circles) linked to it."""
    def short(t, n=30):
        t = t.replace("Running: ", "").replace("Says: ", "“")
        return t if len(t) <= n else t[:n - 1] + "…"
    rows, y, W = [], 0, 420
    for a in agents:
        hs = a["helpers"]
        per = 3
        lines = max(1, -(-len(hs) // per))
        h = 104 * lines + 14
        cy = y + h / 2
        live = a["idle"] < 90
        col = "#6c757d" if a["kind"] == "run" else "#1d2330"
        g = [f'<g class="{"live" if live else "idle"}">']
        for i, hp in enumerate(hs):
            hx, hy = 178 + (i % per) * 88, y + 40 + (i // per) * 104
            g.append(f'<path d="M88 {cy:.0f} C 130 {cy:.0f}, 130 {hy}, {hx - 24} {hy}" class="link{" on" if not hp["done"] else ""}"/>')
        g.append(f'<circle cx="52" cy="{cy:.0f}" r="32" fill="{col}" class="node{" pulse" if live else ""}"/>'
                 f'<text x="52" y="{cy + 4:.0f}" class="nl">{e(a["name"][:11])}</text>'
                 f'<text x="52" y="{cy + 46:.0f}" class="sub">{e(a["model"].split("-")[0])}{" · " + e(a["for"]) if a["kind"] == "run" else ""}</text>'
                 f'<text x="52" y="{cy + 59:.0f}" class="sub dim">{e(short(a["doing"], 18))}</text>')
        for i, hp in enumerate(hs):
            hx, hy = 178 + (i % per) * 88, y + 40 + (i // per) * 104
            c = ROLE_COLOURS.get(hp["role"], "#999")
            g.append(f'<circle cx="{hx}" cy="{hy}" r="22" fill="{c}" class="node{" pulse" if not hp["done"] else " done"}"/>'
                     f'<text x="{hx}" y="{hy + 4}" class="nl s">{e(SHORT.get(hp["label"], hp["label"])[:9])}</text>'
                     f'<text x="{hx}" y="{hy + 35}" class="sub">{e(short(hp["task"], 16))}</text>'
                     f'<text x="{hx}" y="{hy + 47}" class="sub dim">{"done" if hp["done"] else e(short(hp["doing"], 16))}</text>')
        g.append("</g>")
        rows.append("".join(g))
        y += h
    return (f'<svg class="map" viewBox="0 0 {W} {max(y, 100)}" role="img" aria-label="Agents working now">'
            + "".join(rows) + "</svg>")


def live_data():
    try:
        return json.loads(subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "live.py"), "--json"],
                                      capture_output=True, text=True, timeout=60).stdout)
    except Exception:
        return None


def live_card(d):
    if not d:
        return ""

    def feed(st):
        return "".join(f'<li><span class="t">{e(x["t"])}</span> {e(x["what"])}</li>' for x in st)

    boxes = []
    for a in d["agents"]:
        live = a["idle"] < 90
        dot = f'<span class="dot{" on" if live else ""}"></span>'
        head = (f'{dot}<b>{e(a["name"])}</b> <span class="muted">{e(a["model"])}'
                + (f' · {e(a["for"])}' if a["kind"] == "run" else "") + "</span>")
        why = f'<div class="muted small">{e(a["why"])}</div>' if a["why"] else ""
        hl = ""
        for h in a["helpers"]:
            hdot = f'<span class="dot{"" if h["done"] else " on"}"></span>'
            state = "done" if h["done"] else e(h["for"])
            hl += (f'<details class="helper"{"" if h["done"] else " open"}><summary>{hdot}<b>{e(h["label"])}</b> '
                   f'<span class="muted">{state} · {e(h["task"])}</span></summary><ul class="feed">{feed(h["steps"])}</ul></details>')
        boxes.append(f'<div class="agent">{head}{why}<div class="now">→ {e(a["doing"])}</div>'
                     f'<details><summary class="muted small">last steps</summary><ul class="feed">{feed(a["steps"])}</ul></details>{hl}</div>')
    body = "".join(boxes) or '<p class="muted">Nobody is working right now.</p>'
    if boxes:
        body = agent_map(d["agents"]) + f'<details><summary class="muted small">Details: each agent\'s last steps</summary>{body}</details>'
    return f'<div class="card"><h2>Now working · {e(d["summary"])}</h2>{body}</div>'


BASE_CSS = """:root{--bg:#f6f7f9;--card:#fff;--fg:#1d2330;--mut:#6b7280;--line:#e5e7eb}
@media (prefers-color-scheme:dark){:root{--bg:#111418;--card:#1a1f26;--fg:#e8eaed;--mut:#9aa3ae;--line:#2a313a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 -apple-system,system-ui,Segoe UI,Roboto,sans-serif}
main{max-width:760px;margin:auto;padding:14px}header{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
h1{font-size:20px;margin:4px 0}h2{font-size:15px;margin:0 0 8px;color:var(--mut);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
h3{font-size:15px;margin:10px 0 4px}h3 small{color:var(--mut);font-weight:400}
.pill{padding:3px 10px;border-radius:99px;color:#fff;font-size:13px;font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:12px 0}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px;text-align:center}
.kpi b{display:block;font-size:24px}.kpi span{font-size:12px;color:var(--mut)}.kpi.alert b{color:#e63946}
@media (max-width:480px){.kpis{grid-template-columns:repeat(2,1fr)}}
ul{margin:4px 0;padding-left:18px}li{margin:3px 0}p{margin:4px 0}a{color:#3b82f6;text-decoration:none}
.muted{color:var(--mut)}.t{color:var(--mut);font-variant-numeric:tabular-nums}code{font-size:13px;overflow-wrap:anywhere;word-break:break-word}td,li,p,summary{overflow-wrap:anywhere}svg{max-width:100%}
i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
.chart{display:flex;gap:8px;align-items:flex-end;height:150px}.bar{flex:1;display:flex;flex-direction:column;align-items:center;height:100%}
.col{flex:1;width:100%;max-width:44px;display:flex;flex-direction:column-reverse;border-radius:6px;overflow:hidden;background:var(--line)}
.seg{width:100%}.n{font-size:12px;color:var(--mut);height:16px}.d{font-size:12px;color:var(--mut);margin-top:4px}
.legend{display:flex;flex-wrap:wrap;gap:10px;font-size:12px;color:var(--mut);margin-top:8px}
.chip{display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:99px;padding:4px 10px;margin:3px;color:var(--fg)}.chip b{margin-left:6px}
table{width:100%;border-collapse:collapse;font-size:14px}td{padding:5px 4px;border-top:1px solid var(--line);vertical-align:top}td.why{color:var(--mut)}
.small{font-size:13px}.agent{border:1px solid var(--line);border-radius:10px;padding:10px;margin:8px 0}
.agent .now{margin:4px 0}.feed{list-style:none;padding-left:4px;font-size:13px;margin:4px 0}.feed li{margin:2px 0}
.helper{margin:6px 0 0 14px;padding-left:8px;border-left:3px solid var(--line)}summary{cursor:pointer}
.map{width:100%;height:auto;margin:4px 0 8px}.map .nl{fill:#fff;font:600 12px sans-serif;text-anchor:middle}.map .nl.s{font-size:10px}
.map .sub{fill:var(--fg);font:11px sans-serif;text-anchor:middle}.map .dim{fill:var(--mut)}.map .done{opacity:.35}
.map .link{fill:none;stroke:var(--line);stroke-width:2}.map .link.on{stroke:#2a9d8f;stroke-dasharray:6 5;animation:flow 1.2s linear infinite}
.map .pulse{animation:pulse 1.6s ease-in-out infinite;transform-box:fill-box;transform-origin:center}.map .idle .node{opacity:.55}
@keyframes pulse{0%,100%{transform:scale(1)}50%{transform:scale(1.08)}}@keyframes flow{to{stroke-dashoffset:-22}}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#9aa3ae;margin-right:6px}.dot.on{background:#2a9d8f;box-shadow:0 0 0 3px rgba(42,157,143,.25)}
.meter{position:relative;height:12px;background:var(--line);border-radius:99px;margin:6px 0 8px}.meter div{height:100%;border-radius:99px}.mark{position:absolute;top:-4px;width:2px;height:20px;background:var(--fg)}
"""


def build():
    now = dt.datetime.now(PKT)
    today = now.date().isoformat()
    alive = time.time() - float(read(os.path.join(L, "tick", "alive"), "0").strip() or 0)
    paused = os.path.exists(os.path.join(TD, "PAUSED"))
    busy = os.path.isdir(os.path.join(L, "lock"))
    try:
        bud = json.loads(subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "budget.py"), "status", "--json"],
                                        capture_output=True, text=True, timeout=120).stdout)
    except Exception:
        bud = None
    if paused:
        clock = ("Paused", "#e9a23b")
    elif alive < 300:
        clock = ("Running", "#2a9d8f")
    else:
        clock = (f"Stopped {int(alive // 60)} min ago", "#e63946")

    wl = worklog(7)
    wl14 = worklog(14)
    done_today = [r for r in wl if r["day"] == today]
    tr = runs(today)
    cap = int(read(os.path.join(TD, "RUN_CAP"), "20").strip() or 20)
    used = sum(1 for r in tr if r["job"] in ("lead", "morning"))
    iss = issues()
    lab = lambda i: {l["name"] for l in i["labels"]}
    mine = [i for i in iss if OWNER in lab(i)]
    urgent = [i for i in iss if "urgent" in lab(i) and OWNER not in lab(i)]
    per_team = Counter()
    for i in iss:
        for t in ("sales", "maintenance", "implementation", "seo", "rnd"):
            if t in lab(i):
                per_team[t] += 1

    # 7-day chart: tasks done per day, stacked by team
    days = [(now.date() - dt.timedelta(days=k)).isoformat() for k in range(6, -1, -1)]
    stack = {d: Counter() for d in days}
    for r in wl:
        if r["day"] in stack:   # a line dated in the future (wrong clock in a run) must not break the page
            stack[r["day"]][team(r["team"])[0]] += 1
    mx = max([sum(c.values()) for c in stack.values()] + [1])
    colours = {v[0]: v[1] for v in TEAMS.values()}
    bars = []
    for d in days:
        segs = "".join(
            f'<div class="seg" style="height:{n / mx * 100:.1f}%;background:{colours.get(t, "#999")}" title="{e(t)}: {n}"></div>'
            for t, n in sorted(stack[d].items()))
        total = sum(stack[d].values())
        label = dt.date.fromisoformat(d).strftime("%a")
        bars.append(f'<div class="bar"><div class="n">{total or ""}</div><div class="col">{segs}</div><div class="d">{label}</div></div>')
    legend = "".join(f'<span><i style="background:{c}"></i>{e(t)}</span>'
                     for t, c in dict((v[0], v[1]) for v in TEAMS.values()).items() if t not in ("Lead",))

    by_team = defaultdict(list)
    for r in reversed(done_today):
        by_team[team(r["team"])[0]].append(r)
    done_html = "".join(
        f'<h3><i style="background:{colours.get(t, "#999")}"></i>{e(t)} <small>{len(rs)}</small></h3><ul>'
        + "".join(f'<li><span class="t">{r["time"]}</span> {inline(r["text"] if len(r["text"]) < 260 else r["text"][:250].rsplit(" ", 1)[0] + " …")}</li>' for r in rs)
        + "</ul>" for t, rs in by_team.items()) or '<p class="muted">Nothing logged yet today.</p>'

    lead_logs = sorted(f for f in os.listdir(L) if f.endswith("-lead.log")) if os.path.isdir(L) else []
    last_lead = ""
    if lead_logs:
        f = lead_logs[-1]
        txt = read(os.path.join(L, f))
        paras = [p for p in txt.strip().split("\n\n") if p.strip()]
        last_lead = f'<p class="muted">{e(f[:10])} {e(f[11:13])}:{e(f[13:15])}</p>' + md("\n\n".join(paras[-2:]) if paras else "(empty)")

    run_rows = "".join(
        f'<tr><td>{r["time"]}</td><td>{e(r["job"])}</td><td class="why">{e(r["why"][:90])}</td></tr>' for r in reversed(tr)
    ) or '<tr><td colspan="3" class="muted">No runs yet today.</td></tr>'
    dl = "".join(
        f'<li><b>{"today" if n == 0 else ("overdue" if n < 0 else f"in {n} d")}</b> · {d:%d %b} · {e(w[:140])}</li>'
        for d, n, w, _ in deadlines()) or '<li class="muted">None in the next 30 days.</li>'
    teams_open = "".join(
        f'<a class="chip" href="https://github.com/{REPO}/issues?q=is%3Aopen+label%3A{t}"><i style="background:{team(t)[1]}"></i>{team(t)[0]} <b>{per_team[t]}</b></a>'
        for t in ("sales", "maintenance", "implementation", "seo", "rnd"))

    def lst(items, empty):
        return "<ul>" + "".join(f"<li>{issue_link(i['number'], i['title'])}</li>" for i in items) + "</ul>" if items else f'<p class="muted">{empty}</p>'

    asks = owner_asks() if mine else {}
    mine = [i for i in mine if not NOTHING_RE.match(asks.get(i["number"], "x"))]

    def ask_lst(items, empty):
        if not items:
            return f'<p class="muted">{empty}</p>'
        li = []
        for i in items:
            a = asks.get(i["number"])
            link = f'<a href="https://github.com/{REPO}/issues/{i["number"]}">#{i["number"]}</a>'
            li.append(f"<li><b>{e(a)}</b> <small class=\"muted\">{link}</small></li>" if a else
                      f'<li>{issue_link(i["number"], i["title"])} <small class="muted">(no "Needs you:" line yet)</small></li>')
        return "<ul>" + "".join(li) + "</ul>"

    live = live_data()
    if hasattr(dash_extra, "page"):  # the company's own layout: gets every part, decides order and wording
        return dash_extra.page({
            "now": now, "clock": clock, "refresh": int(ENV("DASH_REFRESH", "300")), "css": BASE_CSS, "needs": [
                (asks.get(i["number"]) or i["title"], f"https://github.com/{REPO}/issues/{i['number']}") for i in mine],
            "agents": (live or {}).get("agents", []), "live_card": live_card(live), "worklog": wl14,
            "done_today": len(done_today), "done_html": done_html, "budget_card": budget_card(bud), "last_lead": last_lead,
            "teams_open": teams_open, "deadlines_html": dl, "run_rows": run_rows, "board": ENV("BOARD_URL", "")})

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<meta http-equiv="refresh" content="{ENV("DASH_REFRESH", "300")}"><title>{e(ENV("TEAM_NAME", "Agent team"))}</title><style>
""" + BASE_CSS + dash_extra.CSS + f"""footer{{color:var(--mut);font-size:12px;text-align:center;margin:18px 0}}
</style></head><body><main>
<header><h1>{e(ENV("TEAM_NAME", "Agent team"))}</h1><span class="pill" style="background:{clock[1]}">{e(clock[0])}{" · working now" if busy else ""}</span></header>
<p class="muted">Updated {now:%a %d %b, %H:%M} · refreshes every {int(ENV("DASH_REFRESH", "300")) // 60 or 1} min</p>
{live_card(live)}
<div class="kpis">
<div class="kpi{" alert" if mine else ""}"><b>{len(mine)}</b><span>need you</span></div>
<div class="kpi"><b>{len(done_today)}</b><span>tasks done today</span></div>
<div class="kpi"><b>{len(wl)}</b><span>done in 7 days</span></div>
<div class="kpi"><b>{used}/{cap}</b><span>runs today</span></div></div>
<div class="card"><h2>Needs you</h2>{ask_lst(mine, "Nothing. The team is not waiting on you.")}</div>
{dash_extra.business_card(now)}
{dash_extra.products_card(wl14, now)}
<details class="card more" id="done-today"><summary><h2>Done today · {len(done_today)} tasks</h2></summary>{done_html}</details>
<div class="card"><h2>Tasks done, last 7 days</h2><div class="chart">{"".join(bars)}</div><div class="legend">{legend}</div></div>
{budget_card(bud)}
<details class="card more"><summary><h2>More: lead report, open tasks, deadlines, runs</h2></summary>
<h3>Lead's last report</h3>{last_lead or '<p class="muted">No lead run yet.</p>'}
<h3>Open tasks by team</h3>{teams_open}{f'<p><a href="{e(ENV("BOARD_URL"))}">Open the board →</a></p>' if ENV("BOARD_URL") else ""}
<h3>Coming up</h3><ul>{dl}</ul>
<h3>Runs today</h3><table>{run_rows}</table></details>
<footer>Pause the team: <code>touch {e(TD)}/PAUSED</code> · agent-team</footer>
</main><script>
/* the page reloads itself: keep a section the reader opened open (this tab only); default stays collapsed */
document.querySelectorAll("details.card[id]").forEach(function(d){{
  if (sessionStorage.getItem("open-" + d.id) === "1") d.open = true;
  d.addEventListener("toggle", function(){{ sessionStorage.setItem("open-" + d.id, d.open ? "1" : "0"); }});
}});
</script></body></html>"""


def main():
    os.makedirs(L, exist_ok=True)
    page = build()
    out = os.path.join(L, "dashboard.html")
    with open(out + ".tmp", "w") as f:
        f.write(page)
    os.replace(out + ".tmp", out)
    if "--local" in sys.argv or not ENV("DASH_PUBLISH"):
        print(out); return
    r = subprocess.run(["bash", "-c", f'{ENV("DASH_PUBLISH")} "{out}"'], capture_output=True, text=True, timeout=120)
    print((r.stdout or r.stderr).strip()[:300]); sys.exit(r.returncode)


if __name__ == "__main__":
    main()
