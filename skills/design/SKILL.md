---
name: design
description: Decide how something will be built before planning it - options, the interface between systems, who owns each piece of data - and leave the decision written. Use when there is more than one reasonable way, or when two systems or teams meet.
argument-hint: "<what has to be decided>"
---

To decide: $ARGUMENTS

1. Say the problem, what may not change, and how we will know it worked. Read the decisions that exist (`docs/adr/` or where this team keeps them).
2. Two or three options that could really be chosen, one of them the smallest. For each: what it costs, what it makes hard later, how to go back. Recommend one.
3. For each piece of data: one owner. Everyone else reads it or receives a copy, and the page says how old that copy may be.
4. **The interface comes before the code:** routes or messages, fields with types and units, errors, who may call, what happens when the same call arrives twice. Write it where this team keeps contracts, and say if it breaks someone who already uses it.
5. The user chooses. Then write the decision from `${CLAUDE_PLUGIN_ROOT}/templates/decision.md`, and add it to the work record.

A decision that is easy to undo does not need a document: say it in the plan.
