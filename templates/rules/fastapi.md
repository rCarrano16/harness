---
paths: ["**/*.py"]
---
- The contract comes first: routes, fields and errors change in the OpenAPI file before the code.
- Business rules are plain functions without I/O. Routers only translate HTTP.
- Money is `Decimal` built from strings, never `float`. State the rounding mode.
- Every route declares who may call it. No declaration means no access.
- Logs never carry names, tax IDs, account numbers or request bodies.
- A write that can be retried takes an idempotency key.
- Type hints on public functions. Dependencies are injected, so tests can replace them.
