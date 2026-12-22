---
paths: ["**/*.cs", "**/*.csproj", "**/*.aspx", "**/*.cshtml"]
---
- Target .NET Framework as declared in the .csproj. Do not use newer C# or runtime features.
- Before changing behaviour, write a test that records what the code does today, even if it looks wrong.
- Smallest change that solves the task. No drive-by refactoring, no reformatting.
- Money is `decimal`, never `double`. Keep the existing rounding mode and say which one it is.
- An old-style .csproj lists its files: a new .cs file must be added to it.
- Database access goes through the existing repository and stored procedures. Always use parameters.
