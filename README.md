# harness

A Claude Code plugin that takes a work item to a reviewed pull request, with guard rails that run as code, not as advice.
This version has the guard rails, the workflow from task to reviewed change, the work record and the board between sessions.

## Requirements
Claude Code 2.1.295 or later, Python 3.11 or later as `python`, git. No packages to install, no network calls.

## Start
In the folder of the repository:

    python <this folder>/scripts/install.py

It scans for secrets before any AI opens the code, writes the guard rails, runs the tests, installs the plugin, writes a first `CLAUDE.local.md` from the code and proves the guards in a real session. It ends with READY, or with what is missing and how to solve it. Run it again at any time: it completes, updates and checks. Nothing the team keeps in git changes.

To have an assistant do it, say: "Run `python <this folder>/scripts/install.py` here and tell me what it says."

It asks nothing, and stops only for a person:
| It found | You answer with |
|---|---|
| secrets or personal data | look at them, then `--reviewed`. They stay blocked for the assistant |
| tests that could reach something real, or none | `--test-command "<command>"` or `--no-tests` |
| session commands of the repository itself | `--record-dir <its log>` or `--own-record` |
| a company policy that stops plugins or hooks | nothing: ask who looks after the machine |

The live check and the page use the model: a few cents to about one dollar at list price, on the plan or the account that is signed in.

By hand, or to try it for one session: `python scripts/first_contact.py <repo> --history`, `python scripts/setup_repo.py <repo>`, `claude --plugin-dir <this folder>`. `setup_repo.py --shared` writes the files for the whole team, once it adopts the harness.

## Daily use
| Command | When |
|---|---|
| `/harness:start-session` | open the day: where each work stopped |
| `/harness:start-area` | before changing a part you have not read |
| `/harness:implement <task>` | any change, from a small fix to a migration |
| `/harness:end-phase` | close a phase: tests, review, record, documentation, push of your branch. No pull request |
| `/harness:end-session` | pause |
| `/harness:end-worktree` | finish: everything above plus your explanation and the pull request |
| `/harness:doctor` | does each guard really fire here, which one does not and why, and what they stopped |
| `/harness:map` | every rule of an old module, with file, line and code, checked by a script |
| `/harness:design` | choose between options, set the interface and who owns the data, write the decision |
| `/harness:parity` | the same invented cases on the old and the new system, to the cent |
| `/harness:review`, `/harness:respond`, `/harness:sync` | review a change, answer a review or a red pipeline, bring the team's branch |

Code stays locked until a person approves the plan and a test was seen failing. The push waits for tests, an independent
review, the documentation and, for money, imports and security, a person's reading. Run `python scripts/flow.py status` to see what is missing.
A branch without a flow works as always.

## Several sessions at once
Each session has its own worktree and branch: `git worktree add ../<name> -b feature/<name>` in the repository, then open `claude` in that folder. They share a board: who is on what, files changed in two places, messages and reservations
(`python scripts/session_board.py`). With Claude Code they can also talk directly, and messages on the board arrive by themselves.
With GitHub Copilot, run the setup with `--copilot`: it writes the instruction that makes it read and write the same board.

## What the guard rails do
| Guard | Stops |
|---|---|
| data | reading secrets, also through git history, diffs and recursive commands; real data and config files nobody checked; commands that name production |
| redact | secrets and US tax IDs in tool output, hidden before the model sees them |
| git | push to shared branches, force push, skipping hooks, completing or approving a pull request |
| scope | a test writer touching code, an implementer touching tests, a reviewer writing anything |
| phase | code before an approved plan and a failing test; a push before tests, review and documentation |
| board | nothing: asks the person before editing a file that another worktree changed |
| log | nothing: records tokens, time and list-price cost by task, stage and agent |

If a guard crashes or its config is broken, the call is blocked.

### The push check in git
The setup also writes a `pre-push` hook in `.git/hooks`, once for all worktrees. Git itself then refuses the push of a branch whose phase is open, or whose commits are not the code that was tested and reviewed. It holds with any tool and with none.
- A `pre-push` that was already there keeps running first, as `pre-push.before-harness`.
- If the team keeps its hooks in a folder of the repository (`core.hooksPath`, husky), nothing is written there: the setup prints the one line to add.
- A session cannot edit the hooks or point git to others. A person can, and can also push with `git push --no-verify` in their own terminal.
- It does not know who asked for the push: that question stays with the guard above. A branch with no flow passes.
- If python or its copy in `.git/harness/pre-push` is missing, the push is refused with the way to fix it: run the setup again. The copy is refreshed on every setup, so run it after updating the plugin.

## Limits
- Shell commands can be written in endless ways. These guards stop mistakes and the usual shortcuts, not an attacker.
  The real barrier is access: a development account that cannot reach production, and branch policies on the server.
- Known gaps in the data guard: `git archive` or `tar` piped to another command, and diffs fetched from the server
  (`gh pr diff`). Only redaction applies there, so data files are not hidden.
- Redaction knows common secret formats. It does not recognise names or addresses of people.
- Cost is list price from `scripts/prices.json`, dated there. Update it when prices change.

- The phase guard sees the edit tools. Code written through a shell command is not stopped there, but it still needs the review and the tests before the push.
- The plugin is on per folder. A worktree made after the setup receives the personal settings from a `post-checkout` hook of git; one made before, or with hooks kept in the repository (husky), receives them when install.py runs again. Without them no guard works there, except the push check.
- A person's steps (approve, human-read, dismiss, no-test, drop, a baseline in place of a failing test, accepting a difference) are a permission question. Do not add a rule that allows them without asking.
- The board sees one machine.

## Files
- `~/.harness/records/<repository>/`: the work record, outside the repository. Set `record_dir` to use a log that already exists.
- The harness stops shortcuts, not an attacker. A script that hides its own contents and pretends to run outside the session can still take a step of the person. Files changed through the shell before the plan or the test are found at the next step, not at the moment they change. An `accepted.json` written through the shell raises no question, but its reading is asked before the phase closes.
- `.claude/harness.json` (team) and `.claude/harness.local.json` (personal): `deny_paths`, `allow_paths`, `production_markers`, `protected_branches`, `test_paths`, `doc_paths`, `risk_paths` (what a person reads line by line).
- `.git/harness/`: logs and evidence, shared by all worktrees, never committed.
- `python scripts/cost.py <repo> --task <id>`: the cost report.

## Tests
`cd tests && python -m unittest`
