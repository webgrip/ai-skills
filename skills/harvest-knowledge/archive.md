# Archive reference

Contents: [subcommands](#subcommands) · [where sessions are found](#where-sessions-are-found) ·
[the two layers](#the-two-layers) · [evidence](#evidence) · [signals](#signals) ·
[ledger](#ledger) · [masking](#masking) · [limits](#limits)

## Subcommands

| Command | Does |
|---|---|
| `list [ids] [--since D] [--min-person N] [--include-mined] [--all-projects]` | Rank sessions, estimate tokens. |
| `export --out DIR [ids] [--budget-tokens N] [--split-chars N]` | Write both layers and `manifest.json`. |
| `repeats [--min N]` | Prompts typed in N or more sessions. |
| `verify DIGEST... [--session FILE] [--write]` | Look up every evidence quote. Exit 1 when an item is rejected. |
| `show SESSION BLOCK [--chars N]` | Print one transcript record, masked. |
| `current "TEXT"` | Path of the newest session of the project in which the person typed TEXT. |
| `inventory [--repo DIR]` | Every tracked markdown file with its title and second-level headings. |
| `mark MANIFEST` | Record the exported sessions as mined. |
| `decide accepted\|rejected "TITLE" [--reason R]` | Record a plan decision. |
| `decisions` | Print earlier decisions, rejected first. |

Common flags: `--project DIR` (default: the current directory), `--archive DIR` (repeatable),
`--ledger FILE`.

## Where sessions are found

Claude Code writes `projects/<directory>/<session-id>.jsonl` under its configuration
directory, where `<directory>` is the working directory with every non-alphanumeric
character turned into `-`. The scripts read `$CLAUDE_CONFIG_DIR`, `~/.claude` and every
`~/.claude-*` directory, so a machine with one configuration directory per account is
covered. A session counts as this project's when its recorded working directory is the
project directory or lies inside it. Subagent transcripts sit in
`<session-id>/subagents/agent-<id>.jsonl`; `list` counts them, and their hand-back reports
appear in the parent's skeleton as REPORT blocks.

The transcript format is internal to Claude Code and changes between releases. The readers
ignore unknown record types and fields. A session that does not mark who typed a message
falls back to: a user record that is not meta, not a compaction summary, not a sidechain,
carries no tool result and is not a subagent report.

## The two layers

**Typed layer** (`<id>.typed.txt`): the messages a person typed, slash commands, queued
messages and answers to questions, each followed by the tail of the assistant text it replies
to. IDE context, system reminders, command output and subagent reports are removed; pasted
content is replaced by its size. This is where preferences, corrections and decisions are.

**Skeleton** (`<id>.skeleton.txt`): the same typed blocks in order, plus

| Role | Content |
|---|---|
| `ASSISTANT` | The agent's prose, without thinking. |
| `TOOLS` | Lookups collapsed to a count; every acting call on its own line ending in `-> ok`, `-> ERROR` or `-> DENIED` and `@block-id` of its result. |
| `ERROR` | A failed call with the head of the error. |
| `DENIED` | A call the person or a policy refused. |
| `FIXED` | The first success of a tool after it failed: the change that made it work. |
| `SUMMARY` | A compaction summary. |
| `REPORT` | The head of a subagent's hand-back; cite it with kind `report`. |

Tool results are not in the skeleton. `show` prints one in full.

## Evidence

A digest item lists evidence as `<kind> <pointer> "<quote>"`:

```
- **Evidence:**
  - user 1a2b3c4d:9f8e7d6c "never deploy to prod from here"
  - result 1a2b3c4d:0c1d2e3f "cluster prod-east unreachable"
```

`verify` finds the record by session and block prefix, requires that its kind matches, and
looks for the quote after collapsing whitespace, in the raw and the masked text. An
`assistant` record includes the inputs of the tool calls it made, so a full command can be
quoted from its block. A quote holds no double quote character: the line format has no
escape. With pointer
`-` it searches every record of that kind in the `--session` files.

| Verdict | When |
|---|---|
| REJECT | no evidence line, a quote shorter than 12 characters, a record that is missing or of another kind, a quote that is not there, or a PREFERENCE without `user` evidence |
| DOWNGRADE | tagged VERIFIED with no `result` evidence; becomes ASSERTED |
| KEEP | everything else, and every OPEN item |

## Signals

`list` orders sessions by typed messages + 3 x corrections + 2 x denials + 2 x repeated
errors + compactions. The score only orders the table.

- **corrections**: typed messages matching `scripts/correction_patterns.txt`, one regular
  expression per line, case-insensitive. Add your own language there.
- **denied**: failed calls whose text names a permission, a denial, a block or a rejection.
- **repeated**: distinct error heads, digits replaced, that occurred twice or more.

## Ledger

A JSON-lines file per project under `$XDG_STATE_HOME/harvest-knowledge/`
(`~/.local/state` when unset), or `--ledger`. `mark` stores session id and file size:
a session whose file grew since shows as `grown` and is listed again. `decide` stores the
verdict, the title and the reason; Phase 2 reads `decisions` so a rejected item is not
proposed twice. Put the ledger in the repository with `--ledger` when a team shares
decisions.

## Masking

Every export, `show` and dump replaces private key blocks, common token shapes, JWTs, bearer
values, labelled credentials (`password=`, `token:`, `api_key=`) and credentials in URLs by
`<REDACTED>` (`scripts/masking.py`). Masking is best effort: an export still holds the code
and data the session touched, so keep it in a scratch directory and delete it after
Phase 3.

## Limits

| Limit | Value | Reason |
|---|---|---|
| typed messages to be listed | 3 | Below that a session is a probe or a one-shot question. |
| export budget | 600,000 tokens | About six sessions of a hundred thousand tokens; raising it is a deliberate spend. |
| skeleton part | 350,000 characters | One reader finishes a part with room for its digest. |
| assistant block | 2,000 characters | Final reports stay readable; `show` has the rest. |
| report block | 1,200 characters | The head names the finding; the subagent transcript has the rest. |
| acting call | 90 characters | Enough to recognise the command. |
| error head | 400 characters | The first lines carry the message. |
| reply context | 300 characters | Enough to see what "no, the other one" answers. |
| typed block in the skeleton | 3,000 characters | Long pastes stay whole in the typed layer only. |
| quote | 12 characters | Shorter quotes match by accident. |
| repeats | 3 sessions | Typed three times is a pattern, twice is chance. |
| tokens | characters / 4 | An estimate for ordering and budgeting only. |
