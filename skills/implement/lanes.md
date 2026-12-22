# Lanes

## fix
- The test reproduces the bug with invented data and fails because of the bug.
- Find the cause, not the place where it shows. Say why it was not caught.
- If the wrong one is the test, no test can fail first: show the old failure and the arithmetic, and ask the user for `flow no-test`.
- Look for the same mistake elsewhere. Report what you find; fix it here only if it is the same cause.

## feature
- Contract first: inputs, outputs, errors, who may call it. If the team reviews contracts or decision documents, write them where they review.

## refactor
- `flow start "<phase>"`, then `flow baseline -- <test command>` before touching the code.
- If the area has no test, the first phase writes tests that describe what it does today, right or wrong.
- No behaviour change in the same phase. A bug you find is another phase.

## migration
- One branch and one record per pull request. `work_record.py backlog` lists each one in the project file with its way back.
- Order: harness:map the old module, harness:design the interface and the owner of each piece of data, harness:parity before the new code, then the switch.
- The old code is the specification, odd parts included. Never change a rule while moving it: that is another pull request.
- The switch is a setting, off by default. Fill in `templates/cutover.md` of the harness, and rehearse going back before going.
- Reserve the migration number (skill harness:sessions) before you create the file.
- Expand, move, contract: the old path works until the new one is proven.

## money
- If the change computes or stores money, the plan shows three examples with the arithmetic by hand: a normal case, one on each limit, one with rounding. The user confirms them with the plan, and they become the first tests.

## old code that cannot run a test here
- Say what you tried. Record real behaviour as cases: input and output, with invented data, in the repository's test folder.
- Use them as the test if any runner can read them. Otherwise the user decides: `flow no-test "<why>"` asks them, and the reason goes in the pull request.

## research
- Answer, evidence with file and line, what is still unknown, recommendation. Put it where the user asked, or in the record. Then `flow drop`.

## trivial
- Name the proof before the change: the command or the screen that shows it. Then `flow check "<what you did and saw>"`.
