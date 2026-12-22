---
name: sync
description: Bring the team's branch into this one and prove that it still works.
---

1. Commit or stash first: the tree must be clean. Stop and ask if it is not yours to commit.
2. `git fetch`, then merge the team's branch (the one the pull request targets) into this one. Never rebase what was pushed.
3. Conflicts: understand both sides from their commits. Money, import or security in conflict: show both versions and let the user choose.
4. Run the full tests. Compare with before the merge if something fails.
5. If the merge changed how this area works, check its page. Tell the user what arrived that matters for this work.
