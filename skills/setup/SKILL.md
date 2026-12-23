---
name: setup
description: Install or update the harness in this repository with one command that decides by itself, proves the guards in a real session and says READY or what is missing.
argument-hint: "[--record-dir folder] [--own-record]"
disable-model-invocation: true
---

1. Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/install.py" . $ARGUMENTS`, alone in its command, with 20 minutes of time or in the background. It scans for secrets, writes the guard rails, finds and runs the tests, installs the plugin, writes CLAUDE.local.md, checks the guards in a session of its own and brings every worktree up to date. Do not do any of these by hand, and do not ask the user about them.
2. Give the user the result in their language, in this order:
   - READY or NOT READY, first.
   - Each FAIL: what it means for their work and the exact command that solves it. `--reviewed`, `--test-command` and `--no-tests` are answers of the user: they run them in their own terminal. Never answer for them and never look for another way.
   - Each `check`: what they have to look at. The list of places a person reads line by line comes last, and they say if it is right.
   - Never call it ready when the script did not.
3. Company policy in the way: tell them whom to ask and for what, as the script says it. Do not go around it.
4. Guard rails load when a session starts. Ask for a new session before real work.

Only when the user asks for it, `python "${CLAUDE_PLUGIN_ROOT}/scripts/setup_repo.py" .` also has:
- `--shared`: files for the whole team, once the team agreed to adopt the harness.
- `--copilot`: the user also works here with GitHub Copilot, which has no direct message between sessions and no hooks of this plugin.
- `--clear <file>`: a file the user says they checked and is safe for you to read.
- `--protect <branch>`: one more branch the team shares.
