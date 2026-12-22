---
name: record
description: Write the work record of this branch - what was done, what is left, decisions with their reason, open questions. Use in the same answer in which something is decided, finished, postponed or blocked, and when the harness says the record is behind.
---

Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/work_record.py"` with no other way around it: it sets date, id and place. One call per fact.

- `start "<work in one sentence>" --what "<what changes and for whom>"`
- `decision "<what>" --why "<reason in the words of who decided>"` (add `--project` if it holds for the whole project)
- `done "<text>"`, `step "<where it stopped and the next action>"`
- `left`, `question` (someone else answers), `user` (only the user answers): open items of this work
- `waiting`, `risk`, `backlog`: open items of the project
- `resolve <id> "<how, and by whom>"`, `delivered PR <n>`, `show`, `path`

Rules:
- If this repository's instructions already define a work log in another folder, that log wins: follow its format, and set its folder as `record_dir` in `.claude/harness.local.json`. Never keep two. If they define a log only for other repositories, or none, this record is the one: never skip it.
- Someone who did not see the conversation must understand it. Plain sentences, the language of the repository, under 220 characters.
- Write a reason only if someone said it. Your own proposal, once approved, carries the reason you gave.
- A decision from a meeting enters only after the user confirms the exact sentence.
- Roles instead of names. No secrets, no customer data.
- Subagents never write the record. They report, and this session writes.
- The record stays out of commits and pull requests.
