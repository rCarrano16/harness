# Cutover of <module>

Fill this in before the day. A line without an answer stops the cutover.

## Before
- **Key that chooses old or new:** <setting, its values, how long until it takes effect>
- **Which write changes sides:** <the exact table and columns, including those the next operation reads from the row, and every path that writes there today: application, jobs, scripts run by hand>
- **Where the new side writes:** the same table (prove that the old code reads and goes on from what the new one wrote) or its own (prove the copy back: count, sum in cents, and running it twice adds nothing)
- **One side writes, never two:** the key is read inside the transaction that writes. <how the other side is refused, tried with the application's user and with a privileged one, and what still gets past>
- **Compared at the moment of the write:** <before it saves, the new side asks the old rule for its answer and stops if they differ; what can still change between the answer and the save>
- **What the check before going back reads:** <who wrote each row, recorded by the database at the write. The history of the key is not enough: a key changed by hand and put back leaves no trace>
- **Rows older than the switch:** <nobody recorded which side they belong to; what is refused and what a person looks at, without guessing>
- **The race:** an old write was running while the key turned. <what was seen: exactly one result, from one side>
- **Rules frozen until the end:** <settings and code that may not change on either side>
- **Parity:** <cases, differences accepted, date of the last run>
- **Compared on real traffic without using the answer:** <how long, how many calls, differences>
- **Who decides to go, and who decides to go back:**

## Steps
| # | Who | Action | How we know it worked |
|---|---|---|---|

## Going back
- **We go back if:** <numbers, not feelings: errors above x, any difference in cents, time above y>
- **Steps, and minutes they take:** stop the new writes, wait for what is running, check, and only then allow the old ones. <what the user sees meanwhile>
- **Interrupted in the middle:** nobody writes, and the step can be run again. <how it was tried>
- **What was written by the new side meanwhile, and how the old side receives it:**
- **Rehearsed on:** <date, where, who turned it, how long it took, what was seen>. The key is turned by a person; an assistant rehearses on a disposable copy and never turns it in production. Not rehearsed means there is no way back.

## After
- **When the old path is removed:** <date and condition; until then nobody changes it>
