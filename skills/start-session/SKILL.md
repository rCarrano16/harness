---
name: start-session
description: Open a work session - where each piece of work stopped, what waits on whom, and what to do today.
disable-model-invocation: true
---

1. Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/work_record.py" show --all`, `python "${CLAUDE_PLUGIN_ROOT}/scripts/session_board.py"`, `python "${CLAUDE_PLUGIN_ROOT}/scripts/flow.py" status` and `git status -sb`.
2. Compare them. Where the record and git disagree, trust git and say so.
3. A branch of the user with commits and no record: offer to start one from what git shows.
4. Say in at most 8 lines: each work, where it stopped, the next action, what waits on someone, open questions, and files changed in two worktrees.
5. If there are other worktrees, put the name of this session on the board (skill harness:sessions, "Say who you are").
6. Ask what today's work is. If it is in another worktree, tell the user to open a session there.

**Work log:** if this repository's instructions define a work log with steps for this moment, follow those steps when opening the session.
