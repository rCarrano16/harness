---
name: start-area
description: Enter an area of the system before changing it - how it works, where it is, what is risky. Use before planning work in a part of the code this session has not read.
argument-hint: "<area, folder or question>"
---

Area: $ARGUMENTS

1. If `docs/areas/` exists, its folders are the areas: list them, and read the `README.md` of this one and of those it talks to. Then find the page: a Markdown file whose header has `covers:` with these files, in `docs/` or in the folder `areas/` beside the work record (`python "${CLAUDE_PLUGIN_ROOT}/scripts/work_record.py" path` shows where that is).
2. **There is a page.** Read it and check its main claims against the code. Fix what no longer holds.
3. **There is none.** Send `harness:explorer` to map the area: entry points, data in and out, rules with the file and line, what calls it, tests, what is risky. Write the page in the `areas/` folder beside the record, or in `docs/areas/` if the team keeps pages there. Every claim comes from the code; what you could not confirm is marked "not verified".
4. A page starts exactly like this, then says what it does, how it works, where it is and what is risky to change:
   ```
   ---
   role: area
   covers: <files or folders, separated by commas>
   answers: <the questions it answers, in one line>
   ---
   ```
5. Tell the user in at most 8 lines what matters for today's work, and what the page could not answer.

**Work log:** if this repository's instructions define a work log with steps for this moment, follow those steps when entering an area.
