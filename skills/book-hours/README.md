# book-hours

Reconstructs a person's working hours from evidence and books them in
their time tracker. It reads the work and personal calendars, Claude Code
session transcripts, git commits, the tracker's existing entries, and mail
and chat where a connector exists. Every hour lands once, on the task it
belongs to, billable only where a customer pays for it. Clear blocks are
booked and read back; the rest comes back as numbered questions.

`scripts/evidence.py` reads the local sources (Claude Code transcripts and
git history). It is stdlib Python 3.9+, read-only, and makes no network
calls. Calendars, the tracker, mail and chat come from the agent's
connectors.

**Install:**

```text
/plugin install book-hours@ai-skills
```

**Example prompts:**

- "Boek mijn uren voor gisteren en vandaag."
- "Fill in my timesheet for this week from my calendar and sessions."
- "What did I work on yesterday? Log it in ClickUp."
