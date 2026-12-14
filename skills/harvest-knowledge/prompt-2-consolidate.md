You are reconciling thread digests with what this repository already says. Output only:
modify no files.

INPUTS, all given below or readable here:
- the digests, already checked by `harvest.py verify`
- the repository inventory (`harvest.py inventory`): every markdown file with its headings
- earlier decisions (`harvest.py decisions`): items a person accepted or rejected before

STEP 1. Cluster and merge items that express the same knowledge across digests. Keep the
most precise verbatim snippet, union the details, and keep every evidence line and source
session. Surface CONTRADICTIONS between digests: keep both versions, say which is more
credible and why. Never silently pick one.

STEP 2. For every merged item, find where the repository already covers it: pick the
candidate files from the inventory, then read or grep them. Decide exactly one operation:

- NOOP: the repository already says it. Name the path and heading. This is the default;
  proposing nothing is a complete result.
- UPDATE path#heading: the existing text is incomplete or less precise.
- SUPERSEDE path#heading: the existing text says the opposite. Show both; the newer item
  wins only when it is [VERIFIED].
- ADD: nothing covers it. Name the proposed home.
- DROP: not durable, low value, or rejected before (name the earlier decision). List every
  DROP. Never drop silently.

STEP 3. Confidence and admission:
- HIGH: a `result` evidence line shows it, or two or more sessions agree.
- MEDIUM: one session, plausible, no tool result.
- LOW: thin, [OPEN], or reads like a guess. LOW items are proposals to verify, not to write.
- An always-loaded rule is admitted only when the person typed the instruction, or the same
  failure occurred in two or more sessions. One agent's remark in one session is not a rule.
- If you can verify a claim against the repository or its tools, do so and say what you ran.
  Otherwise mark it "needs verification". Never fabricate confirmation.

STEP 4. Choose the cheapest form that would have prevented the problem, in this order:
check (test, lint rule, hook, CI job), script, skill, doc, always-loaded rule. Say why the
cheaper forms do not fit when you choose a more expensive one.

Sort the output by operation, then target path, then title, so two runs over the same
input read the same.

OUTPUT:

# Reconciled Knowledge Set
**Executive summary:** 5-10 bullets of the most important learnings
**Stats:** N items in; NOOP n, UPDATE n, SUPERSEDE n, ADD n, DROP n; contradictions n; low-confidence n

## UPDATE / SUPERSEDE / ADD
### title
- **Operation:** operation and target
- **Type / Confidence / Form:**
- **What / Why it matters / What did not work / Snippet:**
- **Evidence:** the evidence lines, unchanged
- **Retire when:**
- **Sources:** session ids
- **Conflict:** if any

## NOOP (already in the repository)
- title: path#heading

## DROP
- title (reason)

## Personal preferences (returned to the person, not written to the repository)
## Open questions / TODO (not for docs)

If the digests are too many for one pass, process them in batches, then run this prompt once
more over the batch outputs as the final merge.
