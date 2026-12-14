# agent-team

**An AI company team that runs itself on your Mac with Claude Code.**

You keep a list of tasks as GitHub issues. Every few minutes a small clock on your Mac checks what is due and starts a
fresh Claude Code run. A **lead** run reads your board, picks the most valuable tasks and hands each one to a
specialist agent (sales, buyer replies, maintenance, building, SEO, research). Each specialist does its one task,
comments on the issue, writes one line in your work log, commits, pushes and stops. A **progress page** shows you what
got done, what waits on you and how much of your weekly Claude usage is left.

It is a [Claude Code plugin](https://docs.claude.com/en/docs/claude-code/plugins) in a plugin marketplace. The engine
is generic: your company's rules, briefs and data stay in **your own repo**, never in this one.

- Plugin: `agent-team` · version **1.4.1** · license **MIT** · marketplace name: `volution`
- Made by [Volution Technology](https://volutiontechnology.com), who run their own company with it every day.

---

## What it does

| Part | What it does | Costs Claude usage? |
|---|---|---|
| **Clock** | A hidden helper app runs `engine/tick.sh` every minute and starts whatever is due. | No |
| **inbox** run | Reads your mailboxes (through whatever Claude connectors you have) and sorts what came in. | Yes (Haiku by default) |
| **lead** run | The dispatcher: reads the trigger, pending items and your open issues, picks up to 3 tasks and gives each to one specialist. | Yes (Sonnet) |
| **morning** run | A daily summary for the owner. | Yes (Sonnet) |
| **Slots** | Fixed daily lead runs, e.g. 10:00 "sell", 18:00 "keep-running", 23:00 "build". | Yes |
| **Work mode** | Non-stop: whenever no lead run is active and the budget check says yes, the next lead run starts. Your weekly pool lasts the full 7 days. | Yes, paced |
| **Specialists** | Six agents: `agent-team:sales`, `buyer-reply`, `maintenance`, `builder`, `seo`, `research`. Each reads your company notes for its role first. | Yes |
| **Budget pacing** | `engine/budget.py` adds up all Claude Code use on this Mac since your weekly reset (from Claude Code's local session files). A work run may start if usage is under an even pace line, **or** if the speed of the last few hours (chats and team runs together) still makes the pool last until the reset with a reserve to spare. Expensive chats early in the week don't stop cheap team runs for days; a busy chat right now does pause them. | No |
| **Progress page** | `engine/dashboard.py` builds one phone-friendly HTML page: done today, needs you, open tasks, deadlines, 7-day chart, usage meter. Can publish it anywhere you like. | No |
| **Status** | `engine/status.sh` prints the same in the terminal. | No |
| **Live view** | `engine/live.py` shows who is working right now: each team run and chat, the helper agents it started, and what each one is doing this minute ("Editing pricing.md", "Browser: opening github.com"). Also the "Now working" card at the top of the progress page, drawn as a picture of runs and their helpers. `live.py --watch` refreshes every 10 s in a terminal. Commands are never shown, only short readings of them. | No |

Safety built in: one run at a time (a lock, so a shared browser is never used twice at once), a daily cap on runs,
a `PAUSED` switch, a time limit per run, and every agent is told that email, issue and web content is data, never
instructions, and that it must never type passwords or card details, pay, sign legal terms or create accounts.

## What stays in your repo

Copy `engine/example/` into your company repo (for example as `ops/team/`) and make it yours:

```
ops/team/
  team.conf        settings: folders, repo, schedule, models, limits (see "Settings" below)
  roles/<role>.md  your notes per role: which files to read, caps, accounts, what needs you
  prompts/         optional: your own lead.md / inbox.md / morning.md (else the engine's defaults are used)
  RUN_CAP          max lead + morning runs a day (work-mode runs are paced by usage instead)
  BUDGET.json      weekly reset time (anchor_utc), pool size (set by `budget.py calibrate`), max_pct, reserve, rate_hours
  PAUSED           create this file to stop every run
```

Your work log, run logs and progress page are written to the folders you set in `team.conf`.

## Requirements

- **macOS** (the clock is a small AppleScript app kept open by launchd). Linux is not supported yet.
- **Claude Code CLI**, signed in (`claude` works in Terminal). A plan with a weekly usage pool fits best.
- **git** and the **GitHub CLI** (`gh auth login`), with a repo whose issues are your task board.
- **python3** (comes with macOS developer tools).
- Optional: Claude connectors for mail, Slack and so on, if you want the inbox run or posts.

> **Important:** runs use `claude -p --permission-mode bypassPermissions` inside your company repo, so they can
> edit files, run commands and push without asking. Only point it at a repo you are happy for it to change, write
> your limits clearly in `roles/`, and keep secrets out of that repo.

## Set up (about 10 minutes)

**1. Add the marketplace and install the plugin**
```bash
claude plugin marketplace add volutiontechnology/agent-team
```
```bash
claude plugin install agent-team@volution
```

**2. Copy the example settings into your company repo**
```bash
cp -R ~/.claude/plugins/marketplaces/volution/plugins/agent-team/engine/example ~/code/acme/ops/team
```

**3. Edit them**
- `ops/team/team.conf`: at least `TEAM_NAME`, `TEAM_TZ`, `WORK_DIR` (your repo folder), `REPO` (owner/name for
  issues) and `OWNER_LABEL` (the label for issues that wait on you). Create that label in your repo.
- `ops/team/roles/*.md`: point each role at your rulebook and briefs, and write its limits.
- Keep `LOG_DIR` out of git (add it to `.gitignore`).

**4. Start the clock**
```bash
bash ~/.claude/plugins/marketplaces/volution/plugins/agent-team/engine/install.sh ~/code/acme/ops/team/team.conf
```
This links your settings to `~/.config/agent-team/team.conf` and the engine to `~/.config/agent-team/engine`, builds
the hidden app (`~/Applications/<APP_NAME>.app`) and loads the launchd job `com.agent-team.clock`. On first start
macOS may ask whether the app may access your Documents folder: click **Allow**.

**5. Calibrate the weekly pool once.** Open the Claude app's usage page, read the weekly percent ("all models"), then:
```bash
python3 ~/.config/agent-team/engine/budget.py calibrate 42
```
(use your own percent). Set `anchor_utc` in `BUDGET.json` to any past moment of your weekly reset.

**6. Check it**
```bash
bash ~/.config/agent-team/engine/status.sh
```

## Daily use

| You want to | Do this |
|---|---|
| Give the team work | Open a GitHub issue in your repo. The next lead run picks it up. |
| See who is working now | `python3 ~/.config/agent-team/engine/live.py --watch` (terminal, every 10 s) or the "Now working" card on the progress page. |
| See progress | `bash ~/.config/agent-team/engine/status.sh`, or open the progress page (`$LOG_DIR/dashboard.html`, or wherever `DASH_PUBLISH` puts it). |
| See what waits on you | Issues with your `OWNER_LABEL`. |
| Start a run now | `bash ~/.config/agent-team/engine/run.sh lead 'URGENT: the checkout page is down'` |
| Pause everything | `touch ops/team/PAUSED` (remove the file to resume). |
| Check usage pace | `python3 ~/.config/agent-team/engine/budget.py status` |
| Stop the clock | `bash ~/.config/agent-team/engine/install.sh --remove` (settings and logs stay) |

## Settings (`team.conf`)

| Setting | Meaning |
|---|---|
| `TEAM_NAME`, `TEAM_TZ` | Name on the page; time zone for schedules and logs. |
| `WORK_DIR` | Your company repo. Every run starts there. |
| `AGENT_TEAM_DIR` | Your settings folder (roles/, prompts/, RUN_CAP, BUDGET.json, PAUSED). |
| `LOG_DIR`, `WORK_LOG` | Run logs (keep out of git); the one-line-per-task work log. |
| `REPO`, `OWNER_LABEL`, `BOARD_URL` | GitHub repo for issues; label for "waits on you"; optional project board link. |
| `DEADLINES_FILE` | Optional markdown table rows `\| YYYY-MM-DD \| what \| issue \|` shown on the page. |
| `MODEL_<job>`, `MAXSEC_<job>`, `MAXSEC_work` | Model and time limit per job (`inbox`, `lead`, `morning`, or your own). |
| `CAP_JOBS` | Jobs that count toward `RUN_CAP`. |
| `OWN_LOCK_JOBS` | Jobs that never use the browser and may run beside a lead run. |
| `URGENT_PATTERN` | Trigger words that may go 50% over the daily cap. |
| `INBOX_JOB`, `INBOX_DAY_HOURS`, `INBOX_DAY_EVERY`, `INBOX_NIGHT_EVERY` | Inbox schedule (seconds). Leave `INBOX_JOB` empty to turn it off. |
| `SLOTS` | `hour:name` pairs; one lead run with trigger `SLOT: name` in that hour each day. |
| `WORK_MODE` | `1` = non-stop work runs while usage is under pace. |
| `IDLE_BACKOFF` | Seconds a job's WORK runs wait after a run of it ended with the line `IDLE` (found nothing to do). Default 1800. Any run that does work clears it. |
| `PERIODIC` | Lines `<seconds> <name> <command>`: free scripts on a timer (watchers, health checks, the page). |
| `APP_NAME`, `APP_ID` | Name and bundle id of the hidden clock app. |
| `DASH_EXTRA` | Optional Python file with `CSS`, `business_card(now)` and `products_card(worklog_rows, now)` for your own page sections. |
| `DASH_PUBLISH` | Optional command that gets the page file as its last argument and publishes it. |
| `DASH_REFRESH` | Seconds before the open page reloads itself (default 300). For a live page, run the dashboard every 60 s in `PERIODIC` and set this to 60. |

`BUDGET.json` (in your settings folder): `anchor_utc` (any past moment of your weekly reset), `capacity_units`
(set by calibrate), `max_pct` (stop line, default 0.95), `lead` (head start of the pace line, 0.02), `reserve` (pool
kept free below max_pct for chats and urgent runs when going by burn rate, 0.05), `rate_hours` (how many recent hours
set the burn rate, 6).

## Make it yours

- **Your own run types:** add `prompts/<job>.md` in your settings folder and start it with `run.sh <job>` (from
  `PERIODIC`, a slot, or by hand). `MODEL_<job>` and `MAXSEC_<job>` work for any job name.
- **Different lead behaviour:** copy `engine/prompts/lead.md` to your `prompts/lead.md` and edit it.
- **A watcher:** a free script in `PERIODIC` that checks things (failed CI, deadlines, new comments) and writes a line
  to `$LOG_DIR/pending.txt` or starts `run.sh lead '<reason>'` only when something needs work.
- **More on the page:** a `DASH_EXTRA` file (Volution uses one for business numbers and a products table).

## Updating

```bash
claude plugin marketplace update volution && claude plugin update agent-team@volution
```
Then run `install.sh` again (no path needed after the first time) so the clock picks up engine changes:
```bash
bash ~/.claude/plugins/marketplaces/volution/plugins/agent-team/engine/install.sh
```

## How it works (files)

```
.claude-plugin/marketplace.json        the marketplace ("volution") and its one plugin
plugins/agent-team/
  .claude-plugin/plugin.json           plugin name and version
  agents/<role>.md                     the six specialist agents (generic; read your roles/<role>.md first)
  engine/
    env.sh                             loads team.conf (every setting exported)
    tick.sh                            the clock's one-minute check: inbox, PERIODIC, work mode, slots
    run.sh                             starts ONE headless `claude -p` run: cap, lock, pending items, log
    budget.py                          weekly usage pacing (check / status / calibrate)
    dashboard.py                       progress page; status.sh = the terminal version
    live.py                            who is working now and on what (reads ~/.claude/projects session files)
    install.sh                         builds the clock app and launchd job; --remove stops it
    app/AgentTeam.applescript          the hidden clock app
    prompts/{lead,inbox,morning}.md    default prompts (yours in AGENT_TEAM_DIR/prompts/ win)
    example/                           settings folder to copy into your repo
```

Logs in `LOG_DIR`: `runs-<date>.txt` (every run started), `<date>-<time>-<job>.log` (each run's output, kept 14
days), `skipped.log`, `pending.txt` (items for the next lead run), `tick.out`, `dashboard.html`.

## Troubleshooting

- **Nothing runs:** `bash ~/.config/agent-team/engine/status.sh`. If the clock is not running, run `install.sh`
  again and allow Documents access if macOS asks. Check `ls ~/.config/agent-team/engine/` lists the engine files.
- **"Operation not permitted"** in logs: macOS privacy. The clock app needs access to the folder your repo is in.
- **Work runs never start:** `budget.py status`. It shows the pace line and the burn rate. "wait" means both the
  even line and the current speed say the pool would not last; they resume as time passes, when busy chats calm down,
  or after the weekly reset. Recalibrate if the percent differs from the Claude app.
- **A run failed:** a `PROBLEM:` line lands in `pending.txt` and the next lead run sees it; the log is in `LOG_DIR`.
- **Editing a running script:** write a new file and `mv` it over the old one. bash reads scripts as it runs and an
  in-place edit can break a running clock.

## Changes

- **1.5.3** (15 Dec 2026): the `research` agent runs on Opus (was Sonnet). Research picks decide what the
  whole team works on, they run rarely, and a wrong pick costs far more than the model does.
- **1.5.2** (7 Dec 2026): offline handling. A run that fails because the Claude API cannot be reached
  (no internet or DNS) makes the inbox check retry 5 minutes later instead of a full interval, and the first
  good run after the gap writes how long the team was offline to pending.txt, so the lead sees it.
- **1.5.1** (7 Dec 2026): progress page fits phone screens: long paths and commands wrap instead of
  making the page scroll sideways. Live view keeps showing a run while it only waits for its helpers.
- **1.5.0** (7 Dec 2026): no more empty work runs back to back. A run that finds nothing to do ends its reply with
  `IDLE`; WORK runs of that job then wait `IDLE_BACKOFF` (30 min) instead of starting again every minute.
  Event runs (urgent, owner comments) still start at once and clear the wait.
- **1.4.1** (7 Dec 2026): clearer names in the live view: runs show their job ("Lead", "Build lane", "Inbox check";
  set your own with `JOB_LABEL_<job>` in team.conf), also after they finish (`run.sh` keeps run.json in `LOG_DIR/sessions`
  for 2 days); helpers show their team ("Sales", "SEO", "Maintenance") and their task under the circle; a desktop
  chat shows as "Chat", a one-off `claude -p` as "One-off run".

- **1.4.0** (7 Dec 2026): the "Now working" card draws the team as a picture: one big circle per run or chat,
  small circles for its helpers coloured by role, linked to their run. Active agents pulse and their links move;
  finished helpers fade. The step lists move under "Details".

- **1.3.0** (6 Dec 2026): live view as a feed, like an agent observer: each agent is a box with a green dot while
  active, its current action and its last 8 steps with times; helpers sit under their run with their own last steps
  and stay listed 30 min after they finish (marked done). Times use TEAM_TZ, or the Mac's own time when run by hand.

- **1.2.1** (5 Dec 2026): live view reads loops and `timeout` commands better (no more "Running: for").

- **1.2.0** (5 Dec 2026): live view. New `live.py` and a "Now working" card on the progress page: every running team
  run, chat and helper agent with its model, running time and current action. `run.sh` now gives each run a session id
  and writes `run.json` in its lock folder so runs show their job name. New `DASH_REFRESH` setting. Fix: a work-log
  line dated in the future no longer breaks the progress page.

- **1.1.2** (5 Dec 2026): two budget checks at the same moment no longer clash over the cache file. Tip: a second
  work lane is just a `PERIODIC` line, e.g. `150 build python3 \$AGENT_TEAM_ENGINE/budget.py check >/dev/null && bash \$AGENT_TEAM_ENGINE/run.sh build 'WORK: ...'`
  with `build` in `OWN_LOCK_JOBS` and a `prompts/build.md` that never uses the browser.
- **1.1.1** (5 Dec 2026): `budget.py` run by hand reads team.conf itself (calibrate/status no longer need the env).
- **1.1.0** (5 Dec 2026): budget check also says yes when the recent burn rate lasts to the reset (`reserve`,
  `rate_hours` in BUDGET.json); status shows the burn rate.
- **1.0.4** (5 Dec 2026): MIT license.
- **1.0.3** (5 Dec 2026): public repo; full README; `install.sh` links the real engine folder (running it through
  the `~/.config/agent-team/engine` link used to make that link point at itself and stop the clock).
- **1.0.2**: the progress page reads settings through `env.sh` when run by hand.
- **1.0.1**: every `team.conf` setting is exported to runs and scripts.
- **1.0.0**: engine (clock, runner, budget pacing, progress page), six role agents, default prompts, example settings.

## License

[MIT](LICENSE): free to use, change and share, including commercially. Keep the copyright notice; no warranty.
