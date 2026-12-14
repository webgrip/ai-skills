---
name: harvest-knowledge
description: Mines finished and live Claude Code sessions for durable knowledge and lands it in the repository as reviewed docs, checks, skills and rules - ranks archived session transcripts by harvest signals without calling a model, exports what the person typed plus a tool-call skeleton with secrets masked, distills each session into a digest whose every item carries a transcript quote a script verifies, reconciles the digests against what the repo already says, and writes only after an approved plan. Use when asked to harvest, mine or distill learnings from this thread or from past, archived or closed Claude Code sessions and their JSONL transcripts, what did we learn this week or month, to turn sessions into docs, runbooks, CLAUDE.md rules or skill candidates, to find prompts typed again and again, to consolidate thread digests, or to run a retrospective over many sessions. Dutch - oogst de kennis uit mijn sessies, wat hebben we geleerd, haal de lessen uit deze thread.
---

# Harvest knowledge: sessions into reviewed repository knowledge

Three phases, each in its own context, each prompt adopted **VERBATIM**: the output format
is what the scripts and the next phase parse.

| Phase | Input | Produces | Prompt |
|---|---|---|---|
| **1 Distill** | one session | a digest; every item carries evidence | [prompt-1-distill.md](prompt-1-distill.md) |
| **2 Reconcile** | verified digests, repo inventory, earlier decisions | one operation per item: NOOP, UPDATE, SUPERSEDE, ADD, DROP | [prompt-2-consolidate.md](prompt-2-consolidate.md) |
| **3 Synthesize** | the reconciled set | a PLAN, then changes on a branch | [prompt-3-synthesize.md](prompt-3-synthesize.md) |

`H` below is `python3 <this skill's directory>/scripts/harvest.py`, run from the root of the
repository the knowledge lands in. No subcommand calls a model.

## Finished sessions (the archive)

1. **Rank:** `H list`. Shows every unmined session that ran in this repository, ordered by
   harvest signals, with a token estimate. Show the table and agree on the selection before
   spending anything. Narrow with `--since YYYY-MM-DD` or session id prefixes.
2. **Export:** `H export --out <scratch>/harvest [ids]`. Writes per session `<id>.typed.txt`
   (only what the person typed), `<id>.skeleton.txt` (what the agent did, tool results
   collapsed) and `manifest.json`. Stops at `--budget-tokens`.
3. **Distill, one background subagent per session** (per part when a skeleton is split), all
   launched together. Brief = preamble, then [prompt-1-distill.md](prompt-1-distill.md)
   verbatim, then output handling:
   - *Preamble:* "You run Phase 1 of harvest-knowledge on a finished session, id `<id>`.
     Read `<path>.typed.txt` first, then all of `<path>.skeleton.txt` in chunks. Blocks are
     labelled `[time ROLE block-id]`; a TOOLS line ends in `@block-id` of its result. A
     block cut short ends in `[+N chars]`: print any block whole with
     `H show <id> <block-id> --chars 20000` before you quote it, a tool result always.
     For this run THIS ENTIRE conversation means those files."
   - *Output handling:* "Write the digest to `<scratch>/digests/<id>.md` and modify no other
     file. Final message: the title, the item count and the three most important items."
4. **Verify:** `H verify --write <scratch>/digests/*.md`. Deletes every item whose quote is
   not in the transcript and downgrades VERIFIED items no tool result shows.
5. **Reconcile:** one subagent, read-only in the repository, gets
   [prompt-2-consolidate.md](prompt-2-consolidate.md) verbatim plus the digests and the
   output of `H inventory` and `H decisions`; it writes `<scratch>/reconciled.md`. More than
   about eight digests: batches, then one final merge.
6. **Synthesize:** [prompt-3-synthesize.md](prompt-3-synthesize.md) verbatim. Present the
   PLAN and **wait for approval**. Write on a branch, one commit per target.
7. **Close:** `H decide accepted|rejected "<title>" --reason "..."` for every planned item,
   then `H mark <scratch>/harvest/manifest.json`.

`H repeats` lists prompts typed in three or more sessions: each is a candidate for a skill
or a command, and belongs in the PLAN.

## The thread you are in

1. Run Phase 1 here with pointer `-` on every evidence line; write the digest to a file.
2. Find this thread's transcript by content, since several sessions share one project
   directory: `H current "<a distinctive sentence the person typed here>"`, then
   `H verify --write <digest> --session <that path>`.
3. Continue at step 5.

## Gotchas

- **Phase 2 modifies no files. Phase 3 writes nothing before the PLAN is approved.**
- **Never hand a raw transcript to a model.** It is unmasked and almost all machine traffic.
  Use the export; `scripts/dump_transcript.py <session>.jsonl` gives one session with
  truncated tool results when the skeleton is too thin.
- **A session belongs to the repository it ran in.** `--all-projects` exists for looking,
  not for landing another repository's knowledge here.
- **Transcripts expire.** Claude Code deletes them after `cleanupPeriodDays` (30 by default):
  harvest before that, or raise the setting.
- **The live transcript lags the conversation.** When `verify` rejects quotes from the last
  turns only, run it again.
- **A distill subagent the model's safeguards stop is skipped and reported.** Security work
  in a session can trip them; do not retry it reworded or distill that session yourself.
- Nothing lands in agent memory. Personal preferences go back to the person as a list.

## Additional resources

- Block labels, evidence format, ledger, signals and every limit with its reason:
  [archive.md](archive.md)
