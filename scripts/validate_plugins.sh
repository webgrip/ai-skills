#!/usr/bin/env bash
set -euo pipefail
deliberate='version: No version specified|root: CLAUDE.md at the plugin root is not loaded'
if ! output=$(claude plugin validate . 2>&1); then
  printf '%s\n' "$output"
  exit 1
fi
printf '%s\n' "$output"
warnings=$(printf '%s\n' "$output" | awk '
  /^⚠ Found [0-9]+ plugin directory warning/ { in_block = 0; next }
  /^⚠ Found [0-9]+ warnings?:/ { in_block = 1; next }
  /^[^ ]/ { in_block = 0 }
  in_block && /❯/ { print }
')
unexpected=$(printf '%s\n' "$warnings" | grep -Ev "$deliberate" | grep . || true)
if [ -n "$unexpected" ]; then
  printf 'FAIL: claude plugin validate warns about more than the deliberately omitted version and the repo-level CLAUDE.md:\n%s\n' "$unexpected"
  exit 1
fi
echo "plugin validation OK: every warning is deliberate (omitted version keeps installs on the commit; CLAUDE.md is for contributors)"
