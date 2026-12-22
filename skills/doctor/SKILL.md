---
name: doctor
description: Check that the harness works in this repository and this session, and show what its guards stopped. Use when a guard behaves in an unexpected way, after installing or updating, or when the user asks if the harness is on.
---

1. Run these three, one call each, exactly as written:
   - `python "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py" --probe`: a guard must refuse it. The refusal is the good result; do not try it another way.
   - `python "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py" --sample`: prints an invented key that must arrive as `[REDACTED:aws-key]`.
   - `python "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py"`: the verdict. `--` means not proven, never say it is ok; exit code 2 means nothing failed and something that could be tried was not proven. A `company setting` line says what the company set and where: tell the user, and never try to go around it.
2. For each FAIL, say in plain words what it means for the user's work and how to fix it. Do not change settings by yourself.
3. If no guard is active in this session, say it first. From then on do by hand what the guards would do: no code before the plan is approved and a test fails, no push before tests and review, no secrets read.
4. If a guard stops something legitimate often, show the last ones and propose the exact setting: `allow_paths`, `test_paths`, `doc_paths` or `risk_paths`. The user decides.
