---
name: end-worktree
description: Finish the work of this branch - review of the whole, documentation, explanation by the user, pull request, then leave the worktree ready to remove.
disable-model-invocation: true
---

**Work log:** if this repository's instructions define a work log with steps for this moment, follow those steps for closing the work, before delivery.

1. Bring the team's branch with harness:sync.
2. Close the phase that is open, if any, with the steps below. If every phase is already closed, start one called "whole" with `--proof check` and review the full difference against the team's branch, not each phase again. It looks for what the phases broke between them.

1. `flow status` lists what is missing. `flow` is `python "${CLAUDE_PLUGIN_ROOT}/scripts/flow.py"`. Solve each item in this order:
   - **Tests:** `flow full` runs the tests of the whole project; what already failed before the change does not count. If they cannot run here, only the user decides (`flow accept-tests "<why>"`), and the reason goes in the pull request. If the status says there is no command, `flow green -- <the repository's full test command>`.
   - **Documentation:** update each page the status lists. Before the review and the reading: nothing changes after them. If nothing changes in it, `flow docs-ok "<page>" "<why>"`.
   - **Review:** if the status does not ask for it, the code is the one already reviewed: do not review again. Otherwise send harness:reviewer the task, the plan, the base commit and the commands that `flow status` shows, never your opinion of the code. Add "focus: data" when the change touches money, SQL or import, and "focus: security" when it touches access, input or secrets. Only when the plan was approved with risk none, call it with the model sonnet; if its RISK line then says anything else, review again with its own model. If it has findings, harness:verifier contests each one. Each finding that holds is a phase of its own: `flow start "fix: <the finding>"`, the test written first and seen failing on the code that still has the defect (`flow red`), then the fix, `flow green` and `flow full`. Never write the test together with the fix. Then review again: send the finding and the commit of the fix, do not say it is solved, and let it open the rest. If the second review still says fix, stop: show the user what is left, what each item costs, and what you would leave for later. For money, SQL or security, whatever is fixed is reviewed again.
   - **The user's reading:** for money, imports and security, first show each test that was seen failing and what the failure said, then the files and the lines to read, and wait. Then `flow human-read`; their screen asks for the confirmation.
2. harness:record-checker compares the harness record (`work_record.py show`) with git, and the pages with the code. Correct what it found.
3. Update the harness record with `work_record.py`: done, left, decisions, current step. It is this kit's own record: a log of another tool that says nothing about this repository is no reason to skip it.
4. `flow close`, alone in its command: closing and pushing together is refused. If it refuses, do what it says. Never drop the flow to get past it.
5. Commit code and documentation together, only the files of this work, in the repository's style.

Then the delivery:
1. **The user explains** what changed, why this way, what can go wrong and how to go back. Ask for it before you show any text. Correct what the code denies.
2. Write the pull request from the record: problem, what changed, evidence (commands, results, the block of `scripts/ci_check.py block`), risk, way back, documentation, exceptions to test first with their reason. Use the team's template if there is one. Do not cite the record's folder: only you have it.
3. Show it, ask to open it, and only then push and open it with the team's tool. Never approve, complete or merge. The user wrote to you since they called this command, so their screen asks before the push: say so first. A failed push tried again is asked too.
4. `python "${CLAUDE_PLUGIN_ROOT}/scripts/work_record.py" delivered PR <number>`.
5. Release reservations and tell the sessions that waited. The worktree is removed after the merge, not now.
6. Say what is left: the pipeline and the comments, with /harness:respond.

**Work log:** if this repository's instructions define a work log with steps for this moment, follow those steps for closing the work, after delivery.
