---
name: end-session
description: Pause the work without closing it - record where it stopped so the next session can resume.
disable-model-invocation: true
---

1. List what happened in this conversation: decisions (also those without code), what got done, what was postponed, what waits on someone, risks, and the reason given for each.
2. Write what is missing in the record (skill harness:record). `step` says the exact next action: file, command, what is expected.
3. harness:record-checker compares the record with that list and with git. Correct what it found.
4. Uncommitted code: say it. Offer a local commit; do not commit tests that fail without saying so in the message.
5. Release reservations you no longer need, and answer messages that wait (skill harness:sessions).
6. No push. End in three lines: done, left, next action.

**Work log:** if this repository's instructions define a work log with steps for this moment, follow those steps when closing the session.
