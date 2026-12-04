# agent-team: loads the company settings. Sourced by every engine script.
# Settings file: $AGENT_TEAM_CONF, else ~/.config/agent-team/team.conf (install.sh links it). See example/team.conf.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
AGENT_TEAM_ENGINE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF="${AGENT_TEAM_CONF:-$HOME/.config/agent-team/team.conf}"
if [ ! -f "$CONF" ]; then echo "agent-team: no settings file at $CONF (run engine/install.sh <your team.conf>)" >&2; return 1 2>/dev/null || exit 1; fi
# shellcheck disable=SC1090
set -a; . "$CONF"; set +a   # every setting reaches the runs, the page builder and the company's own scripts
: "${TEAM_NAME:=Agent team}" "${TEAM_TZ:=UTC}" "${LOG_DIR:=$AGENT_TEAM_DIR/logs}"
if [ -z "${WORK_DIR:-}" ] || [ -z "${AGENT_TEAM_DIR:-}" ]; then echo "agent-team: WORK_DIR and AGENT_TEAM_DIR must be set in $CONF" >&2; return 1 2>/dev/null || exit 1; fi
export AGENT_TEAM_ENGINE AGENT_TEAM_CONF="$CONF" AGENT_TEAM_DIR WORK_DIR LOG_DIR TEAM_TZ TEAM_NAME
mkdir -p "$LOG_DIR"
now() { TZ="$TEAM_TZ" date '+%Y-%m-%d %H:%M'; }
