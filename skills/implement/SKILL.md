---
name: implement
description: Take a task from problem to reviewed change - check it is real, explore, plan, test first, build in phases. Use for any change to code, from a small fix to a migration.
argument-hint: "<task, ticket or problem>"
---

Task: $ARGUMENTS

`flow` below is `python "${CLAUDE_PLUGIN_ROOT}/scripts/flow.py"`. The guard rails read its state: code stays locked until the plan is approved and a test was seen failing.

## 1. Choose the lane and say it
| Lane | When | Differs in |
|---|---|---|
| fix | something is wrong | reproduce first; the plan is a few lines |
| feature | new behaviour | full path |
| refactor | structure changes, behaviour does not | tests pass before and after |
| migration | one system replaces another, or a schema moves | several pull requests, each with a way back; the same cases on both sides |
| research | the answer is a document | ends at step 3 |
| trivial | text, style, simple config | one line of plan, no test first |

The user sees the lane when they approve the plan. Wrong lane: before `flow start`, explore again; after it, the user runs `flow drop` first.

## 2. Open
- On a shared branch, create the feature branch first, named as this repository does.
- `flow explore "<task>" --lane <lane>` prints the rules of that lane. Follow them. Start the work record if it has none (skill harness:record).
- If you have not read this area, use harness:start-area.

## 3. Explore and ask
- Is it real? A defect from a ticket is reproduced, or confirmed in the code, before any plan. If it is not real, record why and stop.
- Where else? Search the same concept in every side: API, jobs, screens, SQL, reports, contracts. Use harness:explorer for wide searches.
- Ask the user what the code cannot answer, with 2 to 4 options and your recommendation, all in one go. Record each answer in the same response.

## 4. Plan
- Money: the plan shows three examples with the arithmetic by hand, before anything else.
- Small phases. Each one has a result you can see, its test, and its files. Say what is out of scope. A phase that was not in the approved plan goes back to the user before `flow start`: nothing enforces this, so it is on you.
- Does it hold for every case, or only the ticket's example?
- Feature, migration or money: harness:plan-critic tries to break the plan. Fix it first.
- Show the plan to the user. When they agree, run `flow approve "<plan in one line>" --risk <none, money, import or security>`. With a risk they read all its code before it goes out; in doubt, it has one. Their screen asks; if it cannot, give them that command for their terminal. Never retry or work around it.

## 5. Build, one phase at a time
1. `flow start "<phase>"`.
2. harness:test-writer writes the test from the behaviour, without seeing a solution. Give it the cases, not the code you imagine.
3. `flow red --expect "<part of the failure>" -- <test command>`. Commit the test.
4. harness:implementer makes it pass. Then `flow green -- <test command>` with the tests of the area, not only the new one.
5. Update the record: done, decisions, what appeared outside the plan, current step. Commit the code locally.
6. Tell the user: what changed for who uses it, why this way, what appeared outside the plan, what waits on them.

A test corrected after its red is seen failing again on code that has the defect. Never hide or empty the code for that: `flow` refuses it. If no such code exists, only the user decides (`flow no-test`).
A trivial change, or a fix of a few lines, may be written by this session instead of the two agents. The evidence is the same.
If the same test fails three times, stop and say what you learned. Do not widen the scope: what you find goes to the backlog.
In Supervised mode (the user asks for it) stop after each phase. The default is Checkpoint: stop only for decisions.

## 6. After the last phase
Do not stop with unreviewed work. In Supervised mode, do this after each phase.
1. `flow full`: the tests of the whole project. If the status says there is no command, `flow green -- <the repository's full test command>`.
2. The review, with harness:reviewer: send the task, the plan, the base commit and the commands of `flow status`, never your opinion. Add "focus: data" for money, SQL or import, "focus: security" for access, input or secrets. Only for a plan approved with risk none, call it with the model sonnet; if its RISK line says anything else, review again with its own model. harness:verifier contests each finding.
3. Each finding that holds is a phase of its own: `flow start "fix: <the finding>"`, the test first and seen failing on the code with the defect (`flow red`), then the fix, `flow green`, `flow full`. Never write the test with the fix. Review again: send the finding and the commit of the fix, not that it is solved. If the second review still says fix, stop and show what is left.
4. `flow status`, then stop before `flow close`. Tell the user: the verdict, what you fixed, and what the status still lists, in its words. Never call the work reviewed while it lists a test or a review. If the reviewer's RISK line names a risk, the line by line reading is required even when the plan said none: give files and lines, not a choice. Then the next step: `/harness:end-phase` to close and push this phase, or `/harness:end-worktree` to finish the work.

Never close and never push by yourself. If the user asks for a change after this, the tests and the review run again on the new code.
