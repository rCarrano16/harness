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

The live check and the page use the model: a few cents to about one dollar at list price, on the plan or the account that is signed in. They run on a middle model whatever the default of the account is, because a script judges both results; `--model <name>` chooses another.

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
| `/harness:review`, `/harness:respond`, `/harness:sync` | review a change, answer the comments of a pull request or a red pipeline, bring the team's branch |
| `/harness:sessions` | who works on what in the other worktrees, files changed in two places, notes between sessions |
| `/harness:record`, `/harness:setup`, `/harness:first-contact` | the work record; the settings of the harness; the scan before an AI reads a repository |

Code stays locked until a person approves the plan and a test was seen failing. The push waits for tests, an independent
review, the documentation and, for money, imports and security, a person's reading. Run `python <folder of the harness>/scripts/flow.py status` to see what is missing; a step that is yours (`approve`, `human-read`) runs the same way, in your own terminal, when the session cannot ask you.
A branch without a flow works as always.

## Several sessions at once
Each session has its own worktree and branch: `git worktree add ../<name> -b feature/<name>` in the repository, then open `claude` in that folder. They share a board: who is on what, files changed in two places, messages and reservations
(`python scripts/session_board.py`). With Claude Code they can also talk directly, and messages on the board arrive by themselves.
With GitHub Copilot, run the setup with `--copilot`: it writes the instruction that makes it read and write the same board.

## What the guard rails do
| Guard | Stops |
|---|---|
| data | reading secrets, also through git history, diffs and recursive commands; real data and config files nobody checked; commands that name production. Asks the person before a query to a database server not listed as free of real data |
| redact | secrets, US tax IDs (SSN, EIN) and the patterns the repository adds, hidden in tool output before the model sees them |
| git | push to shared branches, force push, skipping hooks, completing or approving a pull request. Asks before leaving a branch whose flow is open |
| scope | a test writer touching code, an implementer touching tests, a reviewer writing anything |
| phase | code before an approved plan and a failing test; a push before tests, review and documentation. While code is locked, a tool it does not know asks the person |
| board | nothing: asks the person before editing a file that another worktree changed |
| log | nothing: records tokens, time and list-price cost by task, stage and agent |

If a guard crashes or its config is broken, the call is blocked.

### The push check in git
The setup also writes a `pre-push` hook in `.git/hooks`, once for all worktrees. Git itself then refuses a push to a shared branch, the push of a branch whose phase is open, and one whose commits are not the code that was tested and reviewed. It holds with any tool and with none.

Three layers, each catching what the one before misses: the guard of the tool reads the text of a command and stops the direct way; git stops the push however the command was written; the server (branch policies, the pipeline) stops what a machine with its locks removed would send. The third is the team's, and no local tool replaces it.
- A `pre-push` that was already there keeps running first, as `pre-push.before-harness`.
- If the team keeps its hooks in a folder of the repository (`core.hooksPath`, husky), nothing is written there: the setup prints the one line to add.
- A session cannot edit the hooks or point git to others, and is refused when it names their folder to move or remove it. A person can, and can also push with `git push --no-verify` in their own terminal.
- If the hook vanishes after the setup wrote it, every call of the session is refused until a person runs the setup again. The note that it was installed lives in `~/.harness/installed`, outside the repository.
- What this does not close: a command that hides what it does (a script, a variable, a change of folder first) can remove the hook and push in one go, remove the note in `~/.harness/installed` so that the missing hook is no longer noticed, or push with the checks skipped. Reading the text of a command never closes that. The branch policy of the server does, and it is the first thing to check with the team.
- It does not know who asked for the push: that question stays with the guard above. A feature branch with no flow passes.
- If python or its copy in `.git/harness/pre-push` is missing, the push is refused with the way to fix it: run the setup again. The copy is refreshed on every setup, so run it after updating the plugin.

### The same check on the server
`python scripts/ci_check.py check --base <target branch> --pr-text <file> -- <test command>` is a step for the pipeline of pull requests (`templates/azure-pipelines-harness.yml`). It does not trust what a machine declared: it runs the tests of the change on the code of the target branch, where they must fail, and on the change, where they must pass, and reads the risk from the files that changed. The review and a person's reading cannot be repeated, so they appear as declared, from the block that `ci_check.py block` writes for the text of the pull request. It informs; `--strict` makes it fail the build, when the team decides so. It holds for any tool, and it was tried against a simulated server only.

## Limits
- Shell commands can be written in endless ways. These guards stop mistakes and the usual shortcuts, not an attacker.
  The real barrier is access: a development account that cannot reach production, and branch policies on the server.
- Known gaps in the data guard: `git archive` or `tar` piped to another command, and diffs fetched from the server
  (`gh pr diff`). Only redaction applies there, so data files are not hidden.
- Redaction knows common secret formats, SSN and EIN. It does not recognise names or addresses of people. Add what the business must hide (account numbers, internal ids) as regular expressions in `personal_patterns`.
- The database question sees the clients of the command line (`sqlcmd`, `psql`, `bcp`, `mysql`, `Invoke-Sqlcmd`) that name a server. A script or a test that opens its own connection is not seen: point them at a database with invented data. Bank account and routing numbers have no fixed shape, so nothing hides them until the repository adds its own `personal_patterns`.
- Cost is list price from `scripts/prices.json`, dated there. Update it when prices change.

- The phase guard sees the edit tools. Code written through a shell command is not stopped there, but it still needs the review and the tests before the push.
- The plugin is on per folder. A worktree made after the setup receives the personal settings from a `post-checkout` hook of git; one made before, or with hooks kept in the repository (husky), receives them when install.py runs again. Without them no guard works there, except the push check.
- A person's steps (approve, human-read, dismiss, no-test, drop, a baseline in place of a failing test, accepting a difference) are a permission question. Do not add a rule that allows them without asking. The question of the reading names a `.diff` file with the whole change (in `.git/harness/read/`, secrets masked) and waits while you read it; Claude Code shows only the first lines of a long question.
- Edit and Write in another repository ask the person first. A shell command that writes there is not seen, and neither is an edit in another worktree of this same repository, which is the work of another session.
- The board sees one machine.

## Files
- `~/.harness/records/<repository>/`: the work record, outside the repository. Set `record_dir` to use a log that already exists.
- The harness stops shortcuts, not an attacker. A script that hides its own contents and pretends to run outside the session can still take a step of the person. Files changed through the shell before the plan or the test are found at the next step, not at the moment they change. An `accepted.json` written through the shell raises no question, but its reading is asked before the phase closes.
- `.claude/harness.json` (team) and `.claude/harness.local.json` (personal): `deny_paths`, `allow_paths`, `production_markers`, `protected_branches`, `test_paths`, `doc_paths`, `risk_paths` (what a person reads line by line), `database_ok` (servers with no real data), `personal_patterns`, `test_command`, `record_dir`. Lists add to the defaults, except `test_paths`, `doc_paths` and `test_command`, which replace them (the personal file wins).
- The status line has three rows: where you are (branch, phase), what matters now, and what may run out: model and effort, context, use of the plan in the week (only with a subscription, after the first answer), cost, memory and free disk of this machine. The third is gray until it needs attention: yellow from 70% of context or plan, 85% of memory, or less than 20 GB and a tenth of the disk free; red from 90%, 95% or 5 GB. The cost is an estimate at list price, not what a subscription charges. The row is drawn again when something happens in the session, so in a session at rest the memory is that of the last event. Memory is read on Windows and Linux. Green is good, yellow asks for attention, red is a failure or a conflict, black on yellow is your turn. The words say the same without color (`NO_COLOR` turns it off).
- It shows the last tests **the flow ran** on this branch: when, how many passed and failed, and whether code was edited since. Tests a session runs by itself are not there. `all tests` is the whole project (`flow full`); a phase run again after it shows only if it fails, as `tests of a phase`. A step that the flow refused says `refused`, and failures that were there before the change say so. A new phase shows the run of the one before until its first. The count is the test runner's own summary (pytest, unittest, dotnet test, jest); with another runner the line says only passed or failed.
- The second row shows only what asks you to act or changes what you would do now, while the work is open: `CONFLICT` (a file also changed in another worktree; in small letters with the time when that was seen more than 15 minutes ago, because the board is read again at each message of yours), `YOUR TURN` (the review is over and files wait for your reading, which `/harness:end-phase` asks for), `READY` (nothing is left), `CLOSING` (the command that closes the work is running: nothing to type until its summary), the risk (the plan's and the worst the reviewer named; `not said`, by the plan or by the review, means you will read all the code) and how many other steps are left. That count is of the last step of the flow or of your last message, whichever came later: it goes away when a file is edited, and an edit made through the shell is seen at your next message. Counting again costs time at each message while a phase is open: measured on Windows, 0.3 s more in a small repository and 0.7 s more in one of 5,000 files.
- In a folder that `doc_paths` names, only prose and pictures are documents (`.md`, `.rst`, images, diagrams; name a `.txt` in `doc_paths` if it is one). A script, a query or a contract kept there is code: it is tested, reviewed and read like the rest. A document changed after the person's reading stops nothing; the close and the evidence of the pull request list it.
- `.git/harness/`: logs and evidence, shared by all worktrees, never committed.
- `python scripts/cost.py <repo> --task <id>`: the cost report.

The harness makes no network call and installs no package: every hook is Python from the standard library, in this folder, to be read.

## Tests
`cd tests && python -m unittest`
