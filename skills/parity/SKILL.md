---
name: parity
description: Prove that new code gives the same results as the old system, to the cent - invented cases run on the real old code, recorded, then compared. Use when moving a calculation or an import from one system to another.
argument-hint: "<calculation or module>"
---

Calculation: $ARGUMENTS

`parity` is `python "${CLAUDE_PLUGIN_ROOT}/scripts/parity.py"`; run it without arguments to see the formats. The folder is `tests/parity/<name>/`.

1. **Rules first.** Use the page of the module (harness:map). Every rule, setting and limit has at least one case.
2. **Cases.** Invented data, written before the new code exists. People who know the old system can write or correct them in `cases.csv`, with a spreadsheet: ask them. Include: a normal case; each side of every limit; half a cent, also in the middle steps; zero, null and negative; nothing found; a tie in an `ORDER BY`; each value of each setting; numbers large enough to lose precision. `why` says which rule it tests. Only values that could really be stored: an odd character nobody would type is not worth a case.
3. **Old side.** A small runner loads the real old code, unchanged, on a disposable database or process, and answers the cases. Never a shared server. Never a copy of the rule written by you: that would compare your reading with itself. If the old code cannot run here, stop and say it; the user decides what else counts as proof.
4. `parity old <folder> --source <files of the old code> -- <runner>`. When the old code changes, record again: until the switch, both sides live. Work out three answers by hand before you look. A "weak" field needs another case.
5. **New side.** A second runner calls the public function of the new code. `parity compare <folder> -- <runner>` is the failing test of the phase, and later the green one. It needs no old system, so it also runs in the pipeline.
6. **Each difference** has one of two ends: fix the new code, or the user accepts it, with the reason, in `accepted.json`. Writing there puts the question on their screen. A bug of the old system is kept until the user decides otherwise.
7. **Does it catch errors?** Until `compare` has shown a difference once, an equal run fails with "NOT A PROOF YET". If no real difference appeared, break one rule of the new code on purpose, see the comparison fail, and undo it. Keep the `caught.json` it writes with the cases; never write that file yourself.

Report: how many cases, which rules they cover, the differences and who decided them, and what is still unproven.
