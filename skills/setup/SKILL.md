---
name: setup
description: Prepare a repository for the harness - guard rails from the first-contact scan, rules for its stack and a short CLAUDE.md written from the real code.
argument-hint: "[--shared] [--copilot] [--statusline] [--record-dir folder] [--clear path ...] [--protect branch ...]"
disable-model-invocation: true
---

1. Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/setup_repo.py" . $ARGUMENTS`.
   - Without `--shared`, everything is personal: the files of the team do not change, and git ignores what is written here.
   - Use `--shared` only if the user says the team agreed to adopt the harness.
   - Pass `--clear` only with files the user says they checked.
   - If `other_branches` is not empty, show it and ask which ones the team shares. Run again with `--protect <names>`.
   - If the repository or the user's instructions already define a work log, pass its folder with `--record-dir`.
   - Pass `--copilot` if the user also works here with GitHub Copilot: it has no direct message between sessions and no hooks of this plugin.
   - Offer `--statusline`: branch, step, cost and how full the conversation is, under the prompt. It never replaces one that exists.
   - If the repository has a formatter (ruff, black, prettier) and it is installed, offer to add it to `.claude/harness.local.json`: `"format": ["*.py: ruff format {file}"]`. A formatter in the team's file is ignored on purpose, because it would run a command that came with the repository.
   - If `session_commands_already_here` is not empty, tell the user. Those commands keep their own steps, and the user decides which set to use. Do not edit them.
2. Write the file named in `write_next`, from `${CLAUDE_PLUGIN_ROOT}/templates/CLAUDE.md`:
   - Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/repo_facts.py"` first: folders, README, pipeline, build files and where the sensitive code seems to be. Each command must come from there.
   - Then open only what decides a line of the file: at most 12 files, the money ones first. This is a first version, not a map; each trap you did not see in the code stays out.
   - Run the build and the tests when the tools exist here. Write what you saw. If you could not run one, write "not verified".
   - Read `push_check` in the output to the user as it is. If it says "not installed", show them the line to add and do not add it yourself.
   - If the command for all the tests ran, offer to add it to `.claude/harness.local.json` as a list: `"test_command": ["python", "-m", "pytest"]`. A phase then closes only with it passing, except for what already failed before the change.
   - Write it in the language of the repository's README, or in English. This holds even if the user talks to you in another language.
   - Keep it under 120 lines. Leave out anything a reader gets from the file names.
   - Money, import and security: list the real folders and files of this repository.
   - Where the README and the code disagree, trust the code and tell the user.
3. If a CLAUDE.md already exists, do not change it. Put only what is missing in CLAUDE.local.md.
4. Tell the user: the stack found, what is blocked and why, what could not be verified. Ask them to check the list of sensitive areas, because it decides what a person reads line by line.
5. Guard rails load when a session starts. Ask for a new session before real work.
