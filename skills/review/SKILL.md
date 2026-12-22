---
name: review
description: Review a change without altering it - this branch, or the pull request of a colleague.
argument-hint: "[pull request number or branch]"
---

Target: $ARGUMENTS (empty: this branch against the team's branch)

1. Get the difference without leaving this branch. For a pull request, fetch its branch and compare with the merge base. Read the ticket or description first.
2. Send harness:reviewer the goal and the two commits. Add "focus: data" or "focus: security" only if the change touches them.
3. harness:verifier contests each finding.
4. Show what holds, worst first: file and line, what goes wrong with which input, how to fix. Then what you could not check.
5. For a colleague's change, write each comment as a draft, short and respectful, as a question when you are not sure. Never post, vote or approve. The user does.
