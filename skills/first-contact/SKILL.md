---
name: first-contact
description: Scan a repository for secrets, real data and production hosts before working in it. Use the first time a repository is opened with the harness, or when new config or data files arrive.
argument-hint: "[--history]"
---

The scan is a plain script. It runs without a model and prints places, never values.

1. Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/first_contact.py" . $ARGUMENTS`. Exit code 1 means secrets were found.
2. Report in this order: committed secrets, personal data, files a human should look at, production hosts.
3. If the history was not scanned, say so and offer `--history`.
4. For a committed secret, tell the user to inform the team lead so the owner rotates it. Never open the file, never print the value, never "fix" it by rewriting history.
5. List the sensitive-looking files that are blocked. Ask the user to open each one outside this session and say which are clean. Do not guess.
6. Next step: the user runs the install in their own terminal. With what they looked at, they add `--reviewed`; a file they found clean goes in `allow_paths` of `.claude/harness.local.json`, written by them. Neither is yours to do.
