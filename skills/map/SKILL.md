---
name: map
description: Map a module of an old system before changing or migrating it - every rule with its file, line and code, the places that disagree, and the questions only a person can answer. Use for legacy code; for a quick look at an area use start-area.
argument-hint: "<module, procedure or screen>"
---

Module: $ARGUMENTS

1. **Limit it.** Find the entry points and follow the calls on every side: code, stored procedures, jobs, views, settings, screens, reports, scripts run by hand. Say what is inside and what is outside.
2. **Read it.** Up to about 15 files: read them here. More: one harness:explorer per part, in parallel, and you join the results.
3. **Write the page** where `harness:start-area` puts pages, with the same header. Each rule is one line:
   `- R3. <the rule in plain words>. `path/file.sql:41` `SET @X = @A - @B``
   The code beside the line is copied, not described. A conclusion that no line states is marked "inferred".
4. **Sections:** what it does; entry points; rules; data read and written; settings that change the result; rounding and types at each step; same thing computed in more than one place, and where they disagree; what happens on null, zero, duplicates and running twice; who calls it and what breaks; questions.
5. **Check it.** `python "${CLAUDE_PLUGIN_ROOT}/scripts/check_citations.py" <page> --root <repository>` must pass. Then harness:verifier tries to disprove each rule about money and five others, reading the code, not the page.
6. **Order.** If more than one module will move: one line each with what it depends on, what depends on it, who writes its data, the risk, and its place in the order.
7. **Examples.** For each money result, three examples (normal, a limit, a rounding edge) with the arithmetic step by step from the rules. Then run them on the old system, where it can run on data that can be thrown away, and write what it answered beside your number. If it cannot run here, say so: nobody confirmed the page yet.
8. **Questions.** For each one: what the code shows, why it cannot answer, who may know. A setting in a database is a question until someone reads its value. Put them in the work record.

Business terms that appear for the first time go to `glossary.md` beside the pages: the term, what it means, where it lives in the code, and "to confirm" until a person confirms it.

Tell the user in at most 10 lines: what it does, the rule most likely to surprise, and the questions.
