Turn the reconciled knowledge set below into changes in THIS repository.

Only UPDATE, SUPERSEDE and ADD items are written. Follow the repository's own conventions for
where each kind of document lives; the inventory shows them.

Route each item to the cheapest form that works:
- **check**: a test, lint rule, hook or CI job. Write it, or open a ticket for it when it
  is more than a small change. Do not also write a rule for something a check now enforces.
- **script or skill**: a repeatable procedure. Flag a NEW SKILL candidate with name,
  purpose, when-to-use trigger and source items; extend an existing skill when one owns
  the topic.
- **doc**: a how-to or runbook for a PROCEDURE, the decision record format the repository
  uses for a DECISION, the owning document's troubleshooting section for a GOTCHA, a
  reference page for a FACT or REFERENCE.
- **always-loaded rule** (CLAUDE.md, AGENTS.md, rule files): last resort, only for what an
  agent would otherwise get wrong and cannot infer from the repository. State how many
  lines each such file gains.

For everything you write:
- Reconcile with what exists: merge, do not append a duplicate. A SUPERSEDE replaces the
  old text and says what changed.
- Every path, command, flag and version you cite must exist on the current tree: check
  before writing. A LOW-confidence or "needs verification" item is confirmed against the
  repository first, or left out and listed as deferred. Do not enshrine guesses.
- State the retire-when condition in the form the document already uses for freshness.
- Write the knowledge in the repository's own words. Never paste conversation text, and
  nothing about a person's working habits, into a repository file.
- Knowledge lands only in the repository the sessions ran in. Knowledge about one
  organisation never lands in another organisation's repository or skills; check every
  planned target for leaks in both directions.
- Personal preferences are not written anywhere: return them as a list for the person to
  put in their own instructions. Open items become a TODO list or tickets, not docs.

Show me a PLAN first: a table of item, operation, form, target file and why, plus the
skill candidates and anything conflicting with existing docs. Wait for my approval before
writing. Then write on a branch, one commit per target, and record every item I accepted
or rejected with `harvest.py decide` so a later harvest does not propose it again.
