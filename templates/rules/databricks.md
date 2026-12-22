---
paths: ["**/notebooks/**", "**/databricks.yml"]
---
- Work on code only. Never read cell outputs or table contents.
- Logic goes in importable modules with tests. The notebook only calls them.
- Jobs and schedules are declared in the bundle file, not in the UI.
- Writes are idempotent: running a job twice gives the same table.
