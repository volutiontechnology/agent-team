#!/usr/bin/env bash
# agent-team clock: called every minute by the helper app (install.sh). Starts due jobs in the background, returns.
# Schedule from team.conf:
#   INBOX_JOB, INBOX_DAY_HOURS="9 21", INBOX_DAY_EVERY (s), INBOX_NIGHT_EVERY (s)
#   PERIODIC: lines "<seconds> <name> <command>" (watcher, health checks, dashboard...)
#   SLOTS="10:sell 18:keep-running 23:build"   (lead run with TRIGGER "SLOT: <name>" once in that hour)
#   WORK_MODE=1: whenever no lead runs and budget.py says the week is under pace, start the next WORK run.
. "$(dirname "$0")/env.sh" || exit 1
cd "$AGENT_TEAM_ENGINE" || exit 1
S="$LOG_DIR/tick"; mkdir -p "$S"
now=$(date +%s); h=$((10#$(TZ="$TEAM_TZ" date +%H))); day=$(TZ="$TEAM_TZ" date +%F)
due()  { [ $(( now - $(cat "$S/$1" 2>/dev/null || echo 0) )) -ge "$2" ] && echo "$now" > "$S/$1"; }
once() { [ "$(cat "$S/$1" 2>/dev/null)" != "$day" ] && echo "$day" > "$S/$1"; }
start(){ nohup /bin/bash -c "$1" >> "$LOG_DIR/tick.out" 2>&1 < /dev/null & }
date +%s > "$S/alive"
if [ -n "${INBOX_JOB:-}" ]; then
  set -- ${INBOX_DAY_HOURS:-9 21}
  if [ $h -ge "$1" ] && [ $h -lt "$2" ]; then iv=$(( ${INBOX_DAY_EVERY:-1800} - 30 )); else iv=$(( ${INBOX_NIGHT_EVERY:-3600} - 30 )); fi
  due inbox $iv && start "bash run.sh $INBOX_JOB"
fi
printf '%s\n' "${PERIODIC:-}" | while read -r sec name cmd; do
  [ -n "${cmd:-}" ] && due "$name" $(( sec - 30 )) && start "$cmd"
done
if [ "${WORK_MODE:-0}" = 1 ] && [ ! -d "$LOG_DIR/lock" ] && [ ! -f "$AGENT_TEAM_DIR/PAUSED" ] && due work 120 \
   && python3 budget.py check > "$LOG_DIR/budget-last.txt" 2>&1; then
  start "bash run.sh lead 'WORK: continuous mode, take the next most valuable tasks from the board'"
fi
for s in ${SLOTS:-}; do
  [ $h -eq $((10#${s%%:*})) ] && once "slot${s%%:*}" && start "bash run.sh lead 'SLOT: ${s#*:}'"
done
exit 0
