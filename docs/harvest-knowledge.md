# Why harvest-knowledge works the way it does

The design decisions behind [skills/harvest-knowledge](../skills/harvest-knowledge), each with
the evidence it rests on. Evidence strength is labelled: **measured** (on a real archive, with
the scripts in the skill), **primary** (the source itself was read), **abstract** (only the
paper's abstract was read), **vendor** (a claim by the party selling the thing).

## The problem the first version had

Version 1 was three prompts and no scripts. It could only distill the conversation it ran in,
needed three hand-started contexts with pasting between them, and kept no record of what was
mined. In four months of usage logging it was invoked zero times, while the skills around it
were invoked more than a hundred times each (**measured**, the `skill-usage` log). A skill
nobody runs extracts nothing, so most of this version is about making one command do the
work, and the rest is about not writing things that are wrong.

## Decisions

### 1. Read the archive, and never give a model a raw transcript

One developer's 30-day archive held 316 sessions and 1,086 subagent transcripts in 3.9 GB.
What the person typed was 1.7 MB of that, 0.04 percent; the agent's prose was 13.6 MB. The
rest is tool output, request bodies and subagent traffic (**measured**). The transcript
format is internal to Claude Code and "changes between versions" (**primary**,
[sessions](https://code.claude.com/docs/en/sessions#where-transcripts-are-stored)), so the
readers skip unknown record types and fields and are covered by fixtures.

Transcripts are deleted after `cleanupPeriodDays`, 30 by default (**primary**,
[settings reference](https://code.claude.com/docs/en/settings-reference#cleanupperioddays)).
The same archive's oldest session was 27 days old (**measured**). Harvest inside that window
or raise the setting.

### 2. Two layers: what the person typed, and a skeleton of what the agent did

For the sessions of one repository the typed layer came to about 217,000 tokens for 57
sessions, the skeleton to about 2.9 million (**measured**). The typed layer is where
preferences, corrections and decisions are, and it is cheap enough to read in full. The
skeleton carries the agent's prose, collapsed tool calls and the failures, and points at
tool results instead of including them.

Sources of the idea: a deterministic extractor that keeps only human-typed text
([session-to-memory](https://github.com/unfallenwill/session-to-memory), **primary**), a
skeleton with collapsed tool calls
([compound-engineering](https://github.com/EveryInc/compound-engineering-plugin),
**primary**), and the transcripts' own `origin.kind` marker for who typed a message
([cc-sessions](https://github.com/Smirnov-Labs/claude-skills/pull/22), **primary**).

Two naive filters are known to leak: stringifying array content turns tool results into
"user" text, and task notifications render as user messages
([simonw/claude-code-transcripts#99](https://github.com/simonw/claude-code-transcripts/issues/99),
**primary**). The fixtures hold both shapes.

### 3. Every item carries a quote that a script looks up

An item whose quote is not in the cited transcript record is deleted. `VERIFIED` is reserved
for items with a tool result as evidence; a preference needs evidence the person typed.

Why this strict: in a governed rule-admission loop a reviewer rejected 8 of 89 proposals for
citing evidence that did not exist (**abstract**, [arXiv 2611.29727](https://arxiv.org/abs/2611.29727)),
and the same study warns that rules admitted on their stated evidence still "did not show
measurable held-out effects", so a found quote makes an item honest, not useful;
agent memory propagates its own errors when writes are not checked (**abstract**,
[arXiv 2505.16067](https://arxiv.org/abs/2505.16067)), and stores that write eagerly are the
easier ones to poison through untrusted content (**abstract**,
[arXiv 2606.04329](https://arxiv.org/abs/2606.04329)). The lookup is what
session-to-memory does for its memory files (**primary**).

### 4. Reconcile against the repository, with doing nothing as the default

Phase 2 reads the repository's inventory and decides one operation per item: NOOP, UPDATE,
SUPERSEDE, ADD or DROP. Version 1 inventoried the repository only in Phase 3, after the
knowledge set was already written.

Sources: operations against existing memory instead of regenerating it (**abstract**:
[ExpeL](https://arxiv.org/abs/2308.10144), [Mem0](https://arxiv.org/abs/2504.19413),
[ACE](https://arxiv.org/abs/2510.04618), which names "context collapse, where iterative
rewriting erodes details over time"); invalidating a contradicted fact instead of
deleting it (**abstract**, [Zep](https://arxiv.org/abs/2501.13956)); "proposing nothing is a
complete retro" (compound-engineering, **primary**).

### 5. The cheapest enforceable form, and always-loaded rules last

A lesson goes to a check, then a script or skill, then a doc, and only then to an
always-loaded instruction file. A rule is admitted only when the person typed it or the same
failure occurred in two sessions.

Why: an evaluation of repository context files found that providing them "does not
generally improve task success rates, while increasing inference cost by over 20% on
average", and that they are useful "for specifying non-standard coding practices"
(**abstract**, [arXiv 2602.11988](https://arxiv.org/abs/2602.11988)); curated skills help,
and "focused Skills with at most three modules outperform larger or exhaustive bundles"
(**abstract**, [arXiv 2602.12670](https://arxiv.org/abs/2602.12670)); rule files grow
because tools "add lessons faster than they retire them" (**abstract**,
[arXiv 2610.32578](https://arxiv.org/abs/2610.32578)). Every item therefore names the
condition under which it retires, following compound-engineering's `retire_when`
(**primary**) instead of an age limit.

### 6. A ledger of mined sessions and of decisions

Sessions are keyed on id and file size, so a resumed session is listed again. Accept and
reject decisions are kept so a rejected item is not proposed twice, as in
compound-engineering's decision ledger and
[memory-mine](https://github.com/sandro626/memory-mine)'s `.mined.jsonl` (**primary**).
Modification time is not used as identity: several sessions share a project directory and
any touch re-mines a file ([retro-skill](https://github.com/lufox-digital/retro-skill),
**primary**).

### 7. A dry run before any spend

`list` ranks and estimates without calling a model, and `export` stops at a token budget.
Sources: memory-mine's `--dry-run` (**primary**); mining every turn costs "5-20x" a
session-end batch by its own author's count ([memem](https://github.com/TT-Wang/memem),
**vendor**).

### 8. Masking, and nothing in a shared store

Transcripts are plaintext and contain whatever a tool printed, credentials included
(**primary**, [the .claude directory](https://code.claude.com/docs/en/claude-directory)).
Every export is masked, and exports stay in a scratch directory. Masking is best effort:
even a nine-layer redactor's own documentation says it "does not certify a checkpoint as
safe to publish" (**primary**, [Entire](https://docs.entire.com/security.md)).

Knowledge lands in the repository the session ran in, through a reviewed change. It does not
go to agent memory or a vector store: no product surveyed in December 2026 reviewed a write
before sharing it, and vendors were moving the other way, from memory stores to files in
git (**primary** for [Copilot Memory](https://docs.github.com/en/copilot/concepts/agents/copilot-memory),
whose citation check at read time and expiry are the model for decision 3 and for
retire-when).

## What is deliberately not built

- **Per-turn or session-end mining by hook.** A `SessionEnd` hook has 1.5 seconds by default
  and cannot distill (**primary**, [hooks](https://code.claude.com/docs/en/hooks)); a batch
  over the archive is cheaper and reviewable.
- **Fuzzy automatic merging.** One store with 7,651 observations found simhash merging
  "false-positive dominated" ([claude-mem](https://github.com/thedotmack/claude-mem),
  **primary**). Phase 2 merges by reading.
- **A replay test for every rule.** Keeping a rule only when runs with and without it differ
  (**abstract**, [arXiv 2610.14216](https://arxiv.org/abs/2610.14216)) is the stronger gate
  and is not implemented; the two-session recurrence rule stands in for it.
- **A gold set for extraction quality.** The scripts are tested; the prompts have trigger
  evals only.
