-- agent-team clock: a hidden stay-open app that runs the engine's tick.sh every minute.
-- install.sh builds it into ~/Applications. macOS gives background jobs no access to ~/Documents; this app gets
-- the user's one-time "Allow", so the team's scripts can run there.
on run
	tick()
end run

on idle
	tick()
	return 60
end idle

on tick()
	try
		do shell script "/bin/bash \"$HOME/.config/agent-team/engine/tick.sh\" >/dev/null 2>&1 &"
	end try
end tick
