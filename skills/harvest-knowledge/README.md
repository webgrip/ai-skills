# harvest-knowledge

A skill that turns Claude Code sessions, the one you are in and the ones that already ended,
into **reviewed repository knowledge**: docs, checks, skills and rules, instead of letting the
learnings disappear when the context closes or the transcript is deleted.

1. **Rank** the session archive without calling a model: which sessions held corrections,
   failures that got fixed, refused actions, and how many tokens each would cost to read.
2. **Export** two masked layers per session: what the person typed, and a skeleton of what
   the agent did.
3. **Distill** each session into a digest of typed items (fact, gotcha, decision, procedure,
   reference, preference). Every item carries a quote from the transcript.
4. **Verify** by script: an item whose quote is not in the transcript is deleted, and
   `VERIFIED` survives only with a tool result as evidence.
5. **Reconcile** the digests against what the repository already says. The default
   operation is to do nothing.
6. **Synthesize** after you approve a plan, on a branch, in the cheapest form that works: a
   check before a skill, a skill before a doc, a doc before an always-loaded rule.

Nothing is written to agent memory or a shared store. The design and its evidence are in
[docs/harvest-knowledge.md](../../docs/harvest-knowledge.md).

## Install

**`npx skills` (recommended; works in every agent, not just Claude):**

```bash
npx skills add https://forgejo.webgrip.dev/webgrip/ai-skills.git -s harvest-knowledge -g
```

**Claude Code plugin:**

```
/plugin marketplace add https://forgejo.webgrip.dev/webgrip/ai-skills.git
/plugin install harvest-knowledge@ai-skills
```

**Claude Code (manual):** copy `skills/harvest-knowledge/` into your
project's `.claude/skills/` (shared with your team via git) or `~/.claude/skills/` (just you).

**Claude app / claude.ai:** grab `harvest-knowledge.skill` from the
[latest release](https://forgejo.webgrip.dev/webgrip/ai-skills/releases/latest),
upload it via Settings → Skills (or attach it in a chat), and hit *Save skill*. The archive
scripts need a machine that holds the transcripts, so only the live-thread phases work there.

## Use

- *"Harvest what we learned in this repo this month"*: ranks, exports and distills the
  finished sessions.
- *"Harvest this thread"* at the end of a productive session.
- *"Which prompts do I keep typing?"*: lists skill and command candidates.
- With digests in hand: *"reconcile these digests with the repo"*, then *"synthesize"*.

The scripts need Python 3.9 or newer and nothing else, and make no network calls. To see
what a harvest would cost before spending anything, from the repository root:

```bash
python3 skills/harvest-knowledge/scripts/harvest.py list
```

## Keep your transcripts long enough

Claude Code deletes session transcripts after `cleanupPeriodDays`, 30 by default. Raise it in
your settings if you harvest less often than that.

## Contents

```text
skills/harvest-knowledge/
  SKILL.md                    phase table, the archive and live procedures, gotchas
  archive.md                  subcommands, block labels, evidence format, ledger, limits
  prompt-1-distill.md         the digest prompt (used verbatim)
  prompt-2-consolidate.md     the reconcile prompt (used verbatim)
  prompt-3-synthesize.md      the repository-writing prompt (used verbatim)
  scripts/harvest.py          list, export, repeats, verify, show, current, inventory, mark, decide
  scripts/transcripts.py      transcript readers: typed layer, skeleton, record lookup
  scripts/masking.py          credential masking
  scripts/dump_transcript.py  one session with truncated tool results
  scripts/correction_patterns.txt  phrases that mark a correction; add your language
  fixtures/                   transcripts for the tests
```
