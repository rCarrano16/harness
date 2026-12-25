---
name: end-phase
description: Close a phase or feature without closing the worktree - tests, review, record, documentation, commit and push of this branch. No pull request and no merge.
disable-model-invocation: true
---

The user calling this command authorizes the push of this branch, and nothing else.

Before you ask the user for a step of theirs, look at `flow status`: they may have done it in their own terminal. A step of theirs runs alone in its command. If their screen refuses it or cannot ask, do not retry: give them that same command to run in their own terminal.

1. `flow status` lists what is missing. `flow` is `python "${CLAUDE_PLUGIN_ROOT}/scripts/flow.py"`. Solve each item in this order:
   - **Tests:** `flow full` runs the tests of the whole project; what already failed before the change does not count. If they cannot run here, only the user decides (`flow accept-tests "<why>"`), and the reason goes in the pull request. If the status says there is no command, `flow green -- <the repository's full test command>`.
   - **Documentation:** update each page the status lists, so it says how the code works now. Before the review and the reading: nothing changes after them. If nothing changes in it, `flow docs-ok "<page>" "<why>"`.
   - **Review:** if the status does not ask for it, the code is the one already reviewed: do not review again. Otherwise send harness:reviewer the task, the plan, the base commit and the commands that `flow status` shows, never your opinion of the code. Add "focus: data" when the change touches money, SQL or import, and "focus: security" when it touches access, input or secrets. Only when the plan was approved with risk none, call it with the model sonnet; if its RISK line then says anything else, review again with its own model. If it has findings, harness:verifier contests each one. Each finding that holds is a phase of its own: `flow start "fix: <the finding>"`, the test written first and seen failing on the code that still has the defect (`flow red`), then the fix, `flow green` and `flow full`. Never write the test together with the fix. Then review again: send the finding and the commit of the fix, do not say it is solved, and let it open the rest. If the second review still says fix, stop: show the user what is left, what each item costs, and what you would leave for later. For money, SQL or security, whatever is fixed is reviewed again: a late fix can open a new hole.
   - **The user's reading:** for money, imports and security, first show each test that was seen failing and what the failure said (`flow status` and the record have them), then the files and the lines to read, and wait. Then `flow human-read`; their screen asks for the confirmation.
2. harness:record-checker compares the harness record (`work_record.py show`) with git, and the pages with the code. Correct what it found. Skip it only when all three hold: one phase, the plan and the reviewer said risk none, and the status listed no page.
3. Update the harness record with `work_record.py`: done, left, decisions, current step. It is this kit's own record: a log of another tool that says nothing about this repository is no reason to skip it.
4. `flow close`, alone in its command: the guard checks a push before the line runs, so closing and pushing together is refused. If it refuses, do what it says. Never drop the flow to get past it.
5. Commit code and documentation together, only the files of this work, with a message in the repository's style.
6. `git fetch`, then push this branch only. If the remote branch has commits you do not have, stop and show them. The push goes without a question only once, and only if the user's last message was this command; after any other message of theirs, or when a push that failed is tried again, their screen asks.
7. If another session waits for this phase, tell it (skill harness:sessions).
8. End with: what was pushed, the commit, what is left, the next phase. The worktree stays open.

No pull request, no merge, no force push. If a step fails, stop there and say what failed.
