#!/usr/bin/env bash
# agent-team: install (or repair) the clock on this Mac.
#   bash install.sh /path/to/your/team.conf      first time (later runs can omit the path)
#   bash install.sh --remove                     stop the clock (settings and logs stay)
# Builds the hidden clock app (APP_NAME, default "Agent Team") into ~/Applications and loads launchd job
# com.agent-team.clock, which opens the app at login and every 15 min (no-op while it runs).
# First start: macOS may ask "<app> would like to access files in your Documents folder" -> Allow.
set -uo pipefail
# pwd -P: the real engine folder, never the ~/.config/agent-team/engine link (linking it to itself breaks the clock)
E="$(cd "$(dirname "$0")" && pwd -P)"; C="$HOME/.config/agent-team"; LA="$HOME/Library/LaunchAgents"; U="gui/$(id -u)"
stop_clock() {
  for l in com.agent-team.clock ${OLD_LAUNCHD_LABELS:-}; do launchctl bootout "$U/$l" 2>/dev/null; rm -f "$LA/$l.plist"; done
  osascript -e "tell application \"${APP_NAME:-Agent Team}\" to quit" >/dev/null 2>&1
}
if [ "${1:-}" = --remove ]; then [ -f "$C/team.conf" ] && . "$C/team.conf"; stop_clock; echo "clock stopped"; exit 0; fi
conf="${1:-$C/team.conf}"
[ -f "$conf" ] || { echo "usage: install.sh /path/to/team.conf  (see $E/example/team.conf)"; exit 1; }
conf="$(cd "$(dirname "$conf")" && pwd)/$(basename "$conf")"
mkdir -p "$C" "$LA" "$HOME/Applications"
[ "$conf" = "$C/team.conf" ] || ln -sfn "$conf" "$C/team.conf"
ln -sfn "$E" "$C/engine"
. "$E/env.sh" || exit 1
: "${APP_NAME:=Agent Team}" "${APP_ID:=com.agentteam.clock}"
APP="$HOME/Applications/$APP_NAME.app"
stop_clock
rm -rf "$APP" && osacompile -s -o "$APP" "$E/app/AgentTeam.applescript" || exit 1
plutil -replace LSUIElement -bool true "$APP/Contents/Info.plist"
plutil -replace CFBundleIdentifier -string "$APP_ID" "$APP/Contents/Info.plist"
codesign -f -s - "$APP" 2>/dev/null
cat > "$LA/com.agent-team.clock.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.agent-team.clock</string>
  <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-g</string><string>-a</string><string>$APP</string></array>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>900</integer>
</dict></plist>
PL
launchctl bootstrap "$U" "$LA/com.agent-team.clock.plist" && echo "clock running: $APP (settings $conf, engine $E)"
