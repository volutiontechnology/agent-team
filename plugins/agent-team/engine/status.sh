#!/usr/bin/env bash
# The team at a glance in a terminal:  bash <engine>/status.sh
. "$(dirname "$0")/env.sh" || exit 1
L="$LOG_DIR"; today=$(TZ="$TEAM_TZ" date +%F)
a=$(( $(date +%s) - $(cat "$L/tick/alive" 2>/dev/null || echo 0) ))
echo "== $TEAM_NAME clock: $([ $a -lt 180 ] && echo "running (last tick ${a}s ago)" || echo "STOPPED ${a}s ago -> run engine/install.sh")$([ -f "$AGENT_TEAM_DIR/PAUSED" ] && echo ', PAUSED')"
echo "== $(python3 "$(dirname "$0")/live.py" 2>/dev/null | sed '2,$s/^/  /')"   # who is working and on what
python3 "$(dirname "$0")/budget.py" status 2>/dev/null | sed 's/^/== /'
echo "== Runs today:"; grep -E '^[0-9]{4}-' "$L/runs-$today.txt" 2>/dev/null | tail -10 | sed 's/^/  /'
echo "== Last lead report:"; f=$(ls -t "$L"/*-lead.log 2>/dev/null | head -1); [ -n "$f" ] && tail -12 "$f" | sed 's/^/  /'
[ -n "${WORK_LOG:-}" ] && { echo "== Done today:"; grep "^$today" "$WORK_LOG" | cut -d'|' -f2,3 | cut -c1-170 | tail -10 | sed 's/^/  /'; }
[ -s "$L/pending.txt" ] && { echo "== Waiting for the next lead run:"; sed 's/^/  /' "$L/pending.txt" | cut -c1-160; }
[ -n "${REPO:-}" ] && { echo "== Waiting on you (${OWNER_LABEL:-waiting-on-owner}):"; gh issue list -R "$REPO" -l "${OWNER_LABEL:-waiting-on-owner}" --json number,title --jq '.[] | "  #\(.number) \(.title)"' 2>/dev/null; }
exit 0
