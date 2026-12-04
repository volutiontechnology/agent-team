# agent-team repo: rules for every change

This is a PUBLIC repo. The engine is generic: no company names, paths, people, tokens, emails, channel ids, links
or data from any user's company. Those live in the user's own settings folder (see engine/example/).

Every change to the plugin (engine/, agents/, example/, prompts/, install steps, settings) must, in the same commit:
1. update README.md so it still says exactly what the plugin does and how anyone sets it up and uses it
   (the "What it does", "Settings", "Daily use" and "How it works" sections; new settings go in the Settings table);
2. bump "version" in plugins/agent-team/.claude-plugin/plugin.json (and the version line at the top of README.md);
3. add one line under "Changes" in README.md.
Before pushing: `claude plugin validate .` and `bash -n` on every changed .sh file.
Edit a running script by writing a new file and `mv` over it, never in place (the clock may be running it).
