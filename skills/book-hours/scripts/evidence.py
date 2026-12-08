#!/usr/bin/env python3
"""Print a person's working-day evidence from local sources, read-only.

Usage:
    python3 evidence.py sessions --from 2026-12-07 --to 2026-12-08 [--root DIR] [--tz Europe/Amsterdam]
    python3 evidence.py commits  --from 2026-12-07 --to 2026-12-08 --root DIR --author NAME [--tz ...]

sessions reads Claude Code transcripts under ~/.claude/projects (subagent
transcripts excluded) and prints, per half hour, which sessions had a human
prompt and which only ran on their own, then every human prompt in order.
commits walks the git repositories directly under --root and prints the
author's commits per repository. Nothing leaves the machine.
"""

import argparse
import collections
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

TRANSCRIPTS = Path.home() / ".claude" / "projects"
PROMPT_PREVIEW_CHARS = 140
SLOT_MINUTES = 30
HARNESS_TEXT_MARKERS = ("Tool loaded", "This session is being continued", "[Request interrupted")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", choices=["sessions", "commits"])
    parser.add_argument("--from", dest="start", required=True, type=datetime.date.fromisoformat)
    parser.add_argument("--to", dest="end", required=True, type=datetime.date.fromisoformat)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--author")
    parser.add_argument("--tz", default=None)
    return parser.parse_args()


def zone(name):
    if name:
        return ZoneInfo(name)
    return datetime.datetime.now().astimezone().tzinfo


def human_prompt_text(record):
    if record.get("type") != "user" or record.get("isMeta") or record.get("isSidechain"):
        return None
    content = record.get("message", {}).get("content")
    if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    if not isinstance(content, str):
        return None
    text = content.strip()
    if not text or text.startswith("<") or any(marker in text for marker in HARNESS_TEXT_MARKERS):
        return None
    return " ".join(text.split())[:PROMPT_PREVIEW_CHARS]


def session_label(cwd, transcript):
    project = Path(cwd).name if cwd else transcript.parent.name
    return f"{project}:{transcript.stem[:6]}"


def sessions(args, tz):
    if not TRANSCRIPTS.is_dir():
        sys.exit(f"no Claude Code transcripts at {TRANSCRIPTS}")
    earliest_mtime = datetime.datetime.combine(args.start, datetime.time(), tz).timestamp()
    human_slots = collections.defaultdict(set)
    agent_slots = collections.defaultdict(set)
    prompts = []
    for transcript in TRANSCRIPTS.glob("*/*.jsonl"):
        if transcript.stat().st_mtime < earliest_mtime:
            continue
        records = []
        for line in transcript.open(errors="ignore"):
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
        cwd = next((record["cwd"] for record in records if record.get("cwd")), None)
        if args.root and cwd and not Path(cwd).resolve().is_relative_to(args.root.expanduser().resolve()):
            continue
        label = session_label(cwd, transcript)
        for record in records:
            stamp = record.get("timestamp")
            if not stamp:
                continue
            moment = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(tz)
            if not args.start <= moment.date() <= args.end:
                continue
            slot = moment.replace(minute=moment.minute - moment.minute % SLOT_MINUTES, second=0, microsecond=0)
            text = human_prompt_text(record)
            if text:
                human_slots[slot].add(label)
                prompts.append((moment, label, text))
            else:
                agent_slots[slot].add(label)
    print("# Half hours: H = a person typed a prompt, A = the session only ran on its own")
    for slot in sorted(set(human_slots) | set(agent_slots)):
        human = sorted(human_slots[slot])
        agent_only = sorted(agent_slots[slot] - human_slots[slot])
        print(f"{slot:%a %Y-%m-%d %H:%M}  H: {' '.join(human) or '-'}  A: {' '.join(agent_only) or '-'}")
    print("\n# Human prompts")
    for moment, label, text in sorted(prompts):
        print(f"{moment:%a %H:%M} {label} | {text}")


def commits(args, tz):
    if not args.root or not args.author:
        sys.exit("commits needs --root and --author")
    since = datetime.datetime.combine(args.start, datetime.time(), tz).isoformat()
    until = datetime.datetime.combine(args.end + datetime.timedelta(days=1), datetime.time(), tz).isoformat()
    seen = set()
    for repository in sorted(path.parent for path in args.root.expanduser().glob("*/.git")):
        result = subprocess.run(
            ["git", "-C", str(repository), "log", "--branches", "--remotes", "--no-merges", f"--since={since}", f"--until={until}",
             f"--author={args.author}", "--date=format-local:%a %H:%M", "--pretty=%H %ad %s"],
            capture_output=True, text=True, env={**os.environ, "TZ": str(tz)},
        )
        lines = []
        for line in result.stdout.splitlines():
            commit, _, rest = line.partition(" ")
            if rest and commit not in seen:
                seen.add(commit)
                lines.append(rest)
        if lines:
            print(f"== {repository.name}")
            print("\n".join(sorted(lines)))


def main():
    args = parse_args()
    tz = zone(args.tz)
    if args.source == "sessions":
        sessions(args, tz)
    else:
        commits(args, tz)


if __name__ == "__main__":
    main()
