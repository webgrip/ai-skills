#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
DUMP=scripts/dump_transcript.py
FIXTURE=fixtures/transcript.jsonl
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

fail() {
  echo "FAIL: $1" >&2
  exit 1
}

occurrences() {
  { grep -c -F -- "$1" "$2" || true; }
}

expect_once() {
  [ "$(occurrences "$1" "$WORK/dump.txt")" -eq 1 ] || fail "expected exactly one '$1' in the dump"
}

expect_absent() {
  [ "$(occurrences "$1" "$WORK/dump.txt")" -eq 0 ] || fail "the dump must not contain '$1'"
}

python3 "$DUMP" "$FIXTURE" -o "$WORK/dump.txt" > "$WORK/written.txt" 2> "$WORK/stats.txt"
[ "$(cat "$WORK/written.txt")" = "$WORK/dump.txt" ] || fail "a dump without --split-chars writes exactly the --output file"

expect_once "[SUMMARY] Earlier session about the deploy pipeline"
expect_once "USER] How do we deploy the billing service?"
expect_once "ASSISTANT] Let me check the pipeline."
expect_once "TOOL_CALL] Bash: cat deploy.yml"
expect_once "TOOL_CALL] Edit: deploy.yml :: canary: true"
expect_once "TOOL_CALL] Agent: Research rollout :: Find the rollout runbook"
expect_once "more chars]"
expect_absent "LONG-RESULT-TAIL"
expect_absent "THINKING-MARKER"
expect_once "ROLLOUT-REPORT-BODY"
expect_once "NOTIFICATION-RESULT"
expect_absent "SKILL-BODY-MARKER"
expect_once "Also check the staging config"
expect_once "USER] Also check the staging config"
expect_once "QUEUED_USER] QUEUED-ONLY: and fix the docs too"
expect_once "SUMMARY] COMPACT-SUMMARY: the canary rollout was configured."
expect_once "USER] Second question: what about rollback?"
grep -q -F "2 reports, 1 queued user messages, 2 unreadable lines skipped" "$WORK/stats.txt" \
  || fail "stats line must count reports, queued messages and unreadable lines: $(cat "$WORK/stats.txt")"

python3 "$DUMP" "$FIXTURE" > "$WORK/stdout.txt" 2> /dev/null
cmp -s "$WORK/stdout.txt" "$WORK/dump.txt" || fail "stdout and --output must carry the same dump"

python3 "$DUMP" "$FIXTURE" -o "$WORK/split.txt" --split-chars 200 > "$WORK/parts.txt" 2> /dev/null
[ "$(wc -l < "$WORK/parts.txt")" -ge 2 ] || fail "--split-chars 200 must write more than one part"
first_part=""
while IFS= read -r part; do
  [ -s "$part" ] || fail "part $part is empty"
  if [ -z "$first_part" ]; then
    first_part="$part"
    continue
  fi
  head -n 1 "$part" | grep -q " USER\] " || fail "part $part must start at a user turn"
done < "$WORK/parts.txt"
cat $(cat "$WORK/parts.txt") > "$WORK/joined.txt"
[ "$(occurrences "ROLLOUT-REPORT-BODY" "$WORK/joined.txt")" -eq 1 ] || fail "splitting must keep every block exactly once"
[ "$(grep -c '^\[' "$WORK/joined.txt")" -eq "$(grep -c '^\[' "$WORK/dump.txt")" ] || fail "splitting must keep the block count"

status=0
python3 "$DUMP" "$WORK/missing.jsonl" > /dev/null 2>&1 || status=$?
[ "$status" -eq 2 ] || fail "a missing transcript must exit 2, got $status"

status=0
python3 "$DUMP" "$FIXTURE" --split-chars 200 > /dev/null 2>&1 || status=$?
[ "$status" -eq 2 ] || fail "--split-chars without --output must exit 2, got $status"

printf 'not json\n' > "$WORK/garbage.jsonl"
status=0
python3 "$DUMP" "$WORK/garbage.jsonl" > /dev/null 2>&1 || status=$?
[ "$status" -eq 1 ] || fail "a file with no transcript records must exit 1, got $status"

echo "harvest-knowledge: dump_transcript.py tests passed"

HARVEST=scripts/harvest.py
REPO="$WORK/repo"
ELSEWHERE="$WORK/elsewhere"
ARCHIVE="$WORK/archive"
LEDGER="$WORK/ledger.jsonl"
OUT="$WORK/out"
SECRET="gh$(printf p)_$(printf 'A%.0s' $(seq 1 36))"
MAIN_ID=11111111-1111-4111-8111-111111111111
SECOND_ID=22222222-2222-4222-8222-222222222222
SHORT_ID=33333333-3333-4333-8333-333333333333
FOREIGN_ID=44444444-4444-4444-8444-444444444444

archive_directory() {
  python3 -c 'import pathlib,re,sys; print(re.sub(r"[^A-Za-z0-9]", "-", str(pathlib.Path(sys.argv[1]).resolve())))' "$1"
}

place_session() {
  local fixture="$1" identifier="$2" directory="$3"
  mkdir -p "$ARCHIVE/$(archive_directory "$directory")"
  sed -e "s|__CWD__|$(cd "$directory" && pwd -P)|g" -e "s|__SECRET__|$SECRET|g" -e "s|__ID__|$identifier|g" "$fixture" \
    > "$ARCHIVE/$(archive_directory "$directory")/$identifier.jsonl"
}

harvest() {
  python3 "$HARVEST" "$@" --archive "$ARCHIVE" --project "$REPO" --ledger "$LEDGER"
}

expect_in() {
  grep -q -F -- "$1" "$2" || fail "expected '$1' in $(basename "$2")"
}

expect_not_in() {
  if grep -q -F -- "$1" "$2"; then fail "$(basename "$2") must not contain '$1'"; fi
}

mkdir -p "$REPO/docs" "$ELSEWHERE"
printf '# Deploying\n\n## Staging\n\n## Rollback\n' > "$REPO/docs/deploy.md"
place_session fixtures/archive-session.jsonl "$MAIN_ID" "$REPO"
place_session fixtures/archive-second-session.jsonl "$SECOND_ID" "$REPO"
place_session fixtures/archive-second-session.jsonl "$FOREIGN_ID" "$ELSEWHERE"
head -n 2 fixtures/archive-second-session.jsonl | sed "s|__CWD__|$(cd "$REPO" && pwd -P)|g" \
  > "$ARCHIVE/$(archive_directory "$REPO")/$SHORT_ID.jsonl"

harvest list > "$WORK/list.txt"
expect_in "11111111" "$WORK/list.txt"
expect_in "22222222" "$WORK/list.txt"
expect_not_in "33333333" "$WORK/list.txt"
expect_not_in "44444444" "$WORK/list.txt"
expect_in "2 sessions" "$WORK/list.txt"
expect_in "No model was called" "$WORK/list.txt"
[ "$(sed -n 2p "$WORK/list.txt" | cut -c1-8)" = "11111111" ] || fail "the session with corrections and failures must rank first"
sed -n 2p "$WORK/list.txt" | awk '{ exit !($3 == 4 && $4 == 2 && $5 == 1 && $6 == 1 && $8 == 1) }' \
  || fail "list must count 4 typed, 2 corrections, 1 error, 1 denial, 1 compaction: $(sed -n 2p "$WORK/list.txt")"

harvest list --all-projects > "$WORK/all.txt"
expect_in "44444444" "$WORK/all.txt"

harvest export --out "$OUT" > "$WORK/export.txt"
TYPED="$OUT/$MAIN_ID.typed.txt"
SKELETON="$OUT/$MAIN_ID.skeleton.txt"
expect_in "Deploy the billing service to staging" "$TYPED"
expect_in "never deploy to prod from here" "$TYPED"
expect_in "(replying to: ...Running the deploy now.)" "$TYPED"
expect_in "[pasted content, 18 chars]" "$TYPED"
for marker in IDE-NOISE-MARKER PASTED-BODY-MARKER REMINDER-MARKER THINKING-MARKER API-BLOB-MARKER "Running the deploy now.]"; do
  expect_not_in "$marker" "$TYPED"
done
expect_in "ASSISTANT a1000001] Running the deploy now." "$SKELETON"
expect_in "ERROR r1000001] Bash: deploy --env prod" "$SKELETON"
expect_in "cluster prod-east unreachable" "$SKELETON"
expect_in "FIXED r1000002] Bash: deploy --env staging => deployed billing 1.4.2 to staging-west" "$SKELETON"
expect_in "DENIED r1000004] Bash: rm -rf build" "$SKELETON"
expect_in "1x Read (/repo/deploy.yml) -> ok" "$SKELETON"
expect_in "-> ERROR @r1000001" "$SKELETON"
expect_in "SUMMARY c1000001] COMPACT-MARKER" "$SKELETON"
expect_not_in "canary: true" "$SKELETON"
if grep -r -q -F -- "$SECRET" "$OUT"; then fail "an export must not contain the secret"; fi
expect_in "<REDACTED>" "$TYPED"
expect_in "<REDACTED>" "$SKELETON"
python3 -c 'import json,sys; manifest=json.load(open(sys.argv[1])); assert [entry["id"][:8] for entry in manifest] == ["11111111", "22222222"], manifest' "$OUT/manifest.json" \
  || fail "the manifest must list both exported sessions in rank order"

harvest export --out "$WORK/tight" --budget-tokens 1 > "$WORK/tight.txt"
expect_in "exported 1 sessions" "$WORK/tight.txt"
expect_in "left out by --budget-tokens 1: 22222222" "$WORK/tight.txt"

harvest show 11111111 r1000003 > "$WORK/show.txt"
expect_in "canary: true" "$WORK/show.txt"
harvest show 11111111 a1000001 > "$WORK/show-call.txt"
expect_in "Bash: deploy --env prod --token <REDACTED>" "$WORK/show-call.txt"
expect_not_in "$SECRET" "$WORK/show-call.txt"

harvest repeats --min 3 > "$WORK/repeats.txt"
expect_in "3 sessions  deploy the billing service to staging" "$WORK/repeats.txt"
expect_in "1 prompts typed in 3 or more sessions" "$WORK/repeats.txt"

[ "$(basename "$(harvest current "run the smoke test after")")" = "$MAIN_ID.jsonl" ] \
  || fail "current must find the session by what the person typed, not by modification time"
status=0
harvest current "a sentence nobody typed" > /dev/null 2>&1 || status=$?
[ "$status" -eq 1 ] || fail "current must exit 1 when no session holds the text, got $status"

cat > "$WORK/digest.md" <<'DIGEST'
# Thread Digest: staging deploys
**One-line summary:** deploying the billing service

## Items

### [GOTCHA] Prod is unreachable from the workstation
- **Type:** GOTCHA
- **Verification:** [VERIFIED]
- **What:** A deploy to prod from the workstation fails.
- **Evidence:**
  - result 11111111:r1000001 "cluster prod-east unreachable"

### [PREFERENCE] Never deploy to prod from the workstation
- **Type:** PREFERENCE
- **Verification:** [ASSERTED]
- **What:** Deploys go to staging.
- **Evidence:**
  - user 11111111:u1000002 "never deploy to prod from here"

### [FACT] Staging deploys take the staging flag
- **Type:** FACT
- **Verification:** [VERIFIED]
- **What:** deploy --env staging is the command.
- **Evidence:**
  - assistant 11111111:a1000002 "Switching to staging."

### [FACT] The canary is always on
- **Type:** FACT
- **Verification:** [ASSERTED]
- **What:** Invented.
- **Evidence:**
  - assistant 11111111:a1000002 "the canary is enabled for every service"

### [PREFERENCE] Prefers staging
- **Type:** PREFERENCE
- **Verification:** [ASSERTED]
- **What:** Inferred by the agent.
- **Evidence:**
  - assistant 11111111:a1000002 "Switching to staging."

### [FACT] No evidence at all
- **Type:** FACT
- **Verification:** [ASSERTED]
- **What:** Nothing backs this.

### [OPEN] Is the smoke test wired into CI
- **Type:** OPEN
- **Verification:** [OPEN]
- **What:** Unknown.

## Open questions / unfinished
- none
DIGEST

status=0
harvest verify "$WORK/digest.md" > "$WORK/verify.txt" || status=$?
[ "$status" -eq 1 ] || fail "verify must exit 1 when an item is rejected, got $status"
expect_in "verify: 3 kept, 1 downgraded, 3 rejected" "$WORK/verify.txt"
expect_in "DOWNGRADE [FACT] Staging deploys take the staging flag (no tool result shows it)" "$WORK/verify.txt"
expect_in "The canary is always on (quote not found" "$WORK/verify.txt"
expect_in "Prefers staging (PREFERENCE needs evidence the person typed)" "$WORK/verify.txt"
expect_in "No evidence at all (no evidence line)" "$WORK/verify.txt"
expect_in "### [FACT] The canary is always on" "$WORK/digest.md"

harvest verify --write "$WORK/digest.md" > /dev/null || true
expect_in "## Rejected by verify" "$WORK/digest.md"
expect_not_in "### [FACT] The canary is always on" "$WORK/digest.md"
expect_in "- **Verify note:** downgraded from VERIFIED: no tool result shows it" "$WORK/digest.md"
expect_in "### [OPEN] Is the smoke test wired into CI" "$WORK/digest.md"
expect_in "## Open questions / unfinished" "$WORK/digest.md"
harvest verify "$WORK/digest.md" > "$WORK/verify-again.txt" || fail "a digest rewritten by --write must verify clean"
expect_in "verify: 4 kept, 0 downgraded, 0 rejected" "$WORK/verify-again.txt"

printf '### [FACT] Command quoted from a tool call\n- **Type:** FACT\n- **Verification:** [ASSERTED]\n- **Evidence:**\n  - assistant 11111111:a1000002 "deploy --env staging"\n' > "$WORK/call.md"
harvest verify "$WORK/call.md" > /dev/null || fail "a quote from a tool call's input must verify as assistant evidence"

printf '### [FACT] Live quote\n- **Type:** FACT\n- **Verification:** [ASSERTED]\n- **Evidence:**\n  - user - "always run the smoke test after a deploy"\n' > "$WORK/live.md"
harvest verify "$WORK/live.md" --session "$ARCHIVE/$(archive_directory "$REPO")/$MAIN_ID.jsonl" > /dev/null \
  || fail "pointer - must find the quote in the --session transcript"

python3 "$HARVEST" inventory --repo "$REPO" > "$WORK/inventory.txt"
expect_in "docs/deploy.md :: Deploying :: Staging | Rollback" "$WORK/inventory.txt"

harvest decide rejected "Document the prod cluster name" --reason "already in the runbook" > /dev/null
harvest decisions > "$WORK/decisions.txt"
expect_in "Document the prod cluster name (already in the runbook)" "$WORK/decisions.txt"

harvest mark "$OUT/manifest.json" > /dev/null
harvest list > "$WORK/after.txt"
expect_in "0 sessions" "$WORK/after.txt"
harvest list --include-mined > "$WORK/mined.txt"
expect_in "mined" "$WORK/mined.txt"
printf '\n' >> "$ARCHIVE/$(archive_directory "$REPO")/$MAIN_ID.jsonl"
harvest list > "$WORK/grown.txt"
expect_in "grown" "$WORK/grown.txt"

echo "harvest-knowledge: harvest.py tests passed"
