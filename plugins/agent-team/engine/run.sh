#!/usr/bin/env bash
# agent-team runner: starts ONE fresh headless Claude run and stops.   run.sh <job> [trigger text]
# <job> is a prompt file: $AGENT_TEAM_DIR/prompts/<job>.md (company) or engine/prompts/<job>.md (default).
# Settings (team.conf): MODEL_<job>, MAXSEC_<job>, CAP_JOBS (count toward RUN_CAP), OWN_LOCK_JOBS (never use the
# browser, may run beside a lead), URGENT_PATTERN (trigger words that may go 50% over the cap).
# One run at a time per lock; daily cap in $AGENT_TEAM_DIR/RUN_CAP; WORK triggers are paced by budget.py instead.
set -uo pipefail
. "$(dirname "$0")/env.sh" || exit 1
T="$AGENT_TEAM_DIR"; L="$LOG_DIR"
job="${1:-}"; shift || true; trigger="${*:-scheduled}"
[ -n "$job" ] || { echo "usage: run.sh <job> [trigger]"; exit 2; }
pf="$T/prompts/$job.md"; [ -f "$pf" ] || pf="$AGENT_TEAM_ENGINE/prompts/$job.md"
[ -f "$pf" ] || { echo "agent-team: no prompt for job '$job'"; exit 2; }
eval "model=\${MODEL_$job:-sonnet}; max=\${MAXSEC_$job:-1800}"
today=$(TZ="$TEAM_TZ" date +%F); runs="$L/runs-$today.txt"
[ -f "$T/PAUSED" ] && { echo "$(now) | $job skipped: PAUSED" >> "$L/skipped.log"; exit 0; }

work=0; case "$trigger" in WORK*) work=1; max="${MAXSEC_work:-2400}";; esac
idle="$L/idle-$job"   # last run of this job found nothing to do: WORK runs of it wait IDLE_BACKOFF seconds
if [ $work = 1 ] && [ -f "$idle" ] && [ $(( $(date +%s) - $(stat -f %m "$idle" 2>/dev/null || stat -c %Y "$idle") )) -lt "${IDLE_BACKOFF:-1800}" ]; then
  exit 0
fi
urgent=0; printf '%s' "$trigger" | grep -qE "${URGENT_PATTERN:-URGENT|PROBLEM|OUTAGE}" && urgent=1
cap=$(cat "$T/RUN_CAP" 2>/dev/null || echo 20); hard=$(( cap * 3 / 2 ))
caprx=" ($(echo "${CAP_JOBS:-lead morning}" | tr ' ' '|')) "
used=$(cat "$runs" 2>/dev/null | grep -E "$caprx" | grep -vc ' | WORK')
if [ $work = 0 ] && echo " ${CAP_JOBS:-lead morning} " | grep -q " $job "; then
  if [ "$used" -ge "$hard" ] || { [ "$used" -ge "$cap" ] && [ $urgent = 0 ]; }; then
    echo "$(now) | $job skipped: daily cap ($used runs) | $trigger" >> "$L/skipped.log"; exit 0
  fi
fi

lock="$L/lock"; echo " ${OWN_LOCK_JOBS:-inbox} " | grep -q " $job " && lock="$L/lock-$job"
if ! mkdir "$lock" 2>/dev/null; then
  if [ $(( $(date +%s) - $(stat -f %m "$lock" 2>/dev/null || stat -c %Y "$lock") )) -gt 5400 ]; then rm -rf "$lock"; mkdir "$lock"
  else
    [ "$job" = lead ] && [ $work = 0 ] && printf '%s\n' "$trigger" >> "$L/pending.txt"   # for the next lead run
    echo "$(now) | $job waiting: another run is active" >> "$L/skipped.log"; exit 0
  fi
fi
trap 'rm -rf "$lock"' EXIT

prompt="$(cat "$pf")"$'\n\n'"TRIGGER: $trigger"
if [ "$job" = lead ] && [ -s "$L/pending.txt" ]; then
  prompt="$prompt"$'\n\nPENDING (from earlier ticks and the inbox triage):\n'"$(cat "$L/pending.txt")"
  mv "$L/pending.txt" "$L/pending-taken-$(date +%s).txt"
fi
log="$L/$today-$(TZ="$TEAM_TZ" date +%H%M)-$job.log"
echo "$(now) $job $model | $(printf '%s' "$trigger" | tr '\n' ' ' | cut -c1-120)" >> "$runs"
sid=$(uuidgen 2>/dev/null | tr 'A-Z' 'a-z' || python3 -c 'import uuid;print(uuid.uuid4())')
python3 -c 'import json,sys,time;json.dump({"job":sys.argv[1],"model":sys.argv[2],"trigger":sys.argv[3][:200],"session":sys.argv[4],"log":sys.argv[5],"started":time.time()},open(sys.argv[6],"w"))' \
  "$job" "$model" "$trigger" "$sid" "$(basename "$log")" "$lock/run.json" 2>/dev/null   # for live.py
mkdir -p "$L/sessions" && cp "$lock/run.json" "$L/sessions/$sid.json" 2>/dev/null   # names finished runs too
find "$L/sessions" -name '*.json' -mtime +2 -delete 2>/dev/null
cd "$WORK_DIR" && timeout "$max" claude -p "$prompt" --model "$model" --permission-mode bypassPermissions \
  --session-id "$sid" --output-format text > "$log" 2>&1 < /dev/null
rc=$?
# A run that started no task ends its reply with the line IDLE; any other run clears the backoff.
if [ $rc -eq 0 ] && tail -n 3 "$log" | grep -qx '[[:space:]*`]*IDLE[[:space:]*`.]*'; then touch "$idle"; else rm -f "$idle"; fi
[ $rc -ne 0 ] && echo "PROBLEM: team run '$job' failed (exit $rc), log $(basename "$log")" >> "$L/pending.txt"
# Offline (Claude API unreachable): the inbox check retries 5 min later instead of waiting a full interval,
# and the first good run after the gap reports how long the team was offline.
if head -n 3 "$log" 2>/dev/null | grep -q "^API Error: Can't reach the API server"; then
  [ -f "$L/offline-since" ] || date +%s > "$L/offline-since"
  [ "$job" = "${INBOX_JOB:-}" ] && echo $(( $(date +%s) - ${INBOX_DAY_EVERY:-1800} + 300 )) > "$L/tick/inbox"
elif [ $rc -eq 0 ] && [ -f "$L/offline-since" ]; then
  o=$(cat "$L/offline-since"); rm -f "$L/offline-since"
  echo "PROBLEM: team was offline (Claude API unreachable) from $(TZ="${TEAM_TZ:-UTC}" date -r "$o" +%H:%M 2>/dev/null || date -d "@$o" +%H:%M) for $(( ($(date +%s) - o) / 60 )) min; runs then did nothing. Inbox: read everything since the last-ok time." >> "$L/pending.txt"
fi
find "$L" -name '*.log' -mtime +14 -delete 2>/dev/null; find "$L" -name 'pending-taken-*' -mtime +7 -delete 2>/dev/null
exit $rc
