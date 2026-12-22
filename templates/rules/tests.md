---
paths: ["**/tests/**", "**/*.Tests/**", "**/test_*.py", "**/*Tests.cs"]
---
- A test name says the behaviour, not the method.
- For new behaviour, see the test fail for the expected reason before writing code.
- For refactoring and legacy code, see it green before and after.
- All data is invented. Expected amounts are written as literals, worked out by hand, never copied from the output of the code.
- A test that would still pass with the code wrong is worse than none.
