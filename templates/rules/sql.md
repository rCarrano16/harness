---
paths: ["**/*.sql"]
---
- Business rules live in stored procedures too: search them before saying where a rule is.
- Never run a script against a shared database. Propose it, with its rollback.
- Name the columns. No `SELECT *`, no `NOLOCK` on money.
- Money is `decimal` or `money`. Show where rounding happens.
- A schema change is split: add, migrate, switch readers, and drop in a later release.
