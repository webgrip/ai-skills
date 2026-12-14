#!/usr/bin/env python3
"""Select, export and check finished Claude Code sessions for the harvest-knowledge skill.

No subcommand calls a model. Every export is masked for secrets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dump_transcript import normalize, split_at_user_turns
from transcripts import (
    Session,
    archive_roots,
    error_head,
    estimated_tokens,
    inside,
    load_session,
    mask,
    person_blocks,
    record_kinds,
    record_text,
    render,
    session_file,
    session_files,
    skeleton_blocks,
    subagent_file_count,
    tool_results,
    truncate,
)

SCRIPT_DIRECTORY = Path(__file__).resolve().parent
CORRECTION_PATTERNS_FILE = SCRIPT_DIRECTORY / "correction_patterns.txt"
DEFAULT_MINIMUM_PERSON_MESSAGES = 3
DEFAULT_BUDGET_TOKENS = 600_000
DEFAULT_SPLIT_CHARS = 350_000
DEFAULT_REPEAT_THRESHOLD = 3
DEFAULT_SHOW_CHARS = 6000
MINIMUM_QUOTE_CHARS = 12
REPEAT_TEXT_CHARS = 160
INVENTORY_HEADINGS = 12
REPLY_CONTEXT_MARKER = "\n  (replying to:"
EVIDENCE_PATTERN = re.compile(r'^\s*-\s+(?:\*\*Evidence:\*\*\s*)?(user|assistant|result|report)\s+(\S+)\s+"(.*)"\s*$')
ITEM_HEADING_PATTERN = re.compile(r"^### \[([A-Z]+)\]\s*(.*)$")
VERIFICATION_PATTERN = re.compile(r"\[(VERIFIED|ASSERTED|OPEN)\]")
PERSON_ONLY_TYPES = ("PREFERENCE",)
SCORE_WEIGHTS = {"corrections": 3, "denials": 2, "repeated_errors": 2, "compactions": 1}


@dataclass
class Facts:
    session: Session
    person: list
    skeleton: list
    corrections: int
    errors: int
    denials: int
    repeated_errors: int
    compactions: int
    subagents: int
    state: str

    @property
    def person_tokens(self) -> int:
        return estimated_tokens(len(render(self.person)))

    @property
    def skeleton_tokens(self) -> int:
        return estimated_tokens(len(render(self.skeleton)))

    @property
    def score(self) -> int:
        return len(self.person) + sum(weight * getattr(self, name) for name, weight in SCORE_WEIGHTS.items())


@dataclass
class Evidence:
    kind: str
    pointer: str
    quote: str


@dataclass
class Item:
    lines: list
    kind: str
    title: str

    @property
    def verification(self) -> str:
        for line in self.lines:
            if "**Verification:**" in line:
                match = VERIFICATION_PATTERN.search(line)
                return match.group(1) if match else ""
        return ""

    @property
    def evidence(self) -> list:
        matches = (EVIDENCE_PATTERN.match(line) for line in self.lines)
        return [Evidence(*match.groups()) for match in matches if match]


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def project_slug(project: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(project.resolve()))


def archive_directory_prefixes(project: Path) -> tuple:
    return (project_slug(project), re.sub(r"[^A-Za-z0-9]", "-", str(project.absolute())))


def default_ledger(project: Path) -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / "harvest-knowledge" / f"{project_slug(project)}.jsonl"


def read_ledger(path: Path) -> list:
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def append_ledger(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({**entry, "at": now()}, ensure_ascii=False) + "\n")


def mined_sizes(ledger: list) -> dict:
    return {entry["id"]: entry.get("size") for entry in ledger if entry.get("kind") == "session"}


def session_state(path: Path, sizes: dict) -> str:
    if path.stem not in sizes:
        return "new"
    return "mined" if sizes[path.stem] == path.stat().st_size else "grown"


def correction_patterns() -> list:
    lines = CORRECTION_PATTERNS_FILE.read_text(encoding="utf-8").splitlines()
    return [re.compile(line, re.IGNORECASE) for line in lines if line.strip()]


def typed_text(block_text: str) -> str:
    return block_text.split(REPLY_CONTEXT_MARKER)[0]


def count_corrections(person: list, patterns: list) -> int:
    return sum(1 for block in person if any(pattern.search(typed_text(block.text)) for pattern in patterns))


def session_facts(session: Session, state: str, patterns: list) -> Facts:
    results = list(tool_results(session.records).values())
    failures = [result for result in results if result.failed]
    heads = Counter(error_head(result.text) for result in failures if not result.denied)
    person = person_blocks(session)
    return Facts(
        session=session,
        person=person,
        skeleton=skeleton_blocks(session),
        corrections=count_corrections(person, patterns),
        errors=sum(1 for result in failures if not result.denied),
        denials=sum(1 for result in failures if result.denied),
        repeated_errors=sum(1 for count in heads.values() if count >= 2),
        compactions=sum(1 for record in session.records if record.get("isCompactSummary")),
        subagents=subagent_file_count(session.path),
        state=state,
    )


def wanted(path: Path, arguments: argparse.Namespace) -> bool:
    if arguments.sessions:
        return any(path.stem.startswith(prefix) for prefix in arguments.sessions)
    if arguments.since:
        modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")
        if modified < arguments.since:
            return False
    return True


def selected_facts(arguments: argparse.Namespace) -> list:
    project = Path(arguments.project)
    sizes = mined_sizes(read_ledger(arguments.ledger or default_ledger(project)))
    patterns = correction_patterns()
    chosen = []
    for path in session_files(roots_of(arguments)):
        if not wanted(path, arguments):
            continue
        if not arguments.all_projects and not path.parent.name.startswith(archive_directory_prefixes(project)):
            continue
        state = session_state(path, sizes)
        if state == "mined" and not arguments.include_mined and not arguments.sessions:
            continue
        session = load_session(path)
        if not arguments.all_projects and not inside(session.working_directory, project):
            continue
        facts = session_facts(session, state, patterns)
        if arguments.sessions or len(facts.person) >= arguments.min_person:
            chosen.append(facts)
    return sorted(chosen, key=lambda facts: facts.score, reverse=True)


def facts_row(facts: Facts) -> str:
    return (
        f"{facts.session.identifier[:8]}  {facts.session.started:16s}  {len(facts.person):6d}  {facts.corrections:7d}  "
        f"{facts.errors:6d}  {facts.denials:6d}  {facts.repeated_errors:8d}  {facts.compactions:7d}  {facts.subagents:9d}  "
        f"{facts.person_tokens:8d}  {facts.skeleton_tokens:9d}  {facts.state}"
    )


def command_list(arguments: argparse.Namespace) -> int:
    chosen = selected_facts(arguments)
    print("session   started           person  correct  errors  denied  repeated  compact  subagents  ~tok.typed  ~tok.skel  state")
    for facts in chosen:
        print(facts_row(facts))
    typed = sum(facts.person_tokens for facts in chosen)
    skeleton = sum(facts.skeleton_tokens for facts in chosen)
    print(f"\n{len(chosen)} sessions; about {typed} tokens of typed text, {skeleton} tokens of skeleton. No model was called.")
    return 0


def write_skeleton(directory: Path, facts: Facts, split_chars: int) -> list:
    parts = split_at_user_turns(facts.skeleton, split_chars)
    identifier = facts.session.identifier
    names = [f"{identifier}.skeleton.txt"] if len(parts) == 1 else [
        f"{identifier}.skeleton.part{index}.txt" for index in range(1, len(parts) + 1)
    ]
    for name, blocks in zip(names, parts):
        (directory / name).write_text(render(blocks), encoding="utf-8")
    return names


def session_header(facts: Facts) -> str:
    session = facts.session
    return f"# session {session.identifier} | {session.working_directory} | branch {session.first('gitBranch') or '?'} | started {session.started}\n\n"


def command_export(arguments: argparse.Namespace) -> int:
    chosen = selected_facts(arguments)
    directory = Path(arguments.out)
    directory.mkdir(parents=True, exist_ok=True)
    spent = 0
    exported = []
    left_out = []
    for facts in chosen:
        cost = facts.person_tokens + facts.skeleton_tokens
        if exported and spent + cost > arguments.budget_tokens:
            left_out.append(facts.session.identifier[:8])
            continue
        spent += cost
        typed_name = f"{facts.session.identifier}.typed.txt"
        (directory / typed_name).write_text(session_header(facts) + render(facts.person), encoding="utf-8")
        exported.append(
            {
                "id": facts.session.identifier,
                "transcript": str(facts.session.path),
                "size": facts.session.path.stat().st_size,
                "working_directory": facts.session.working_directory,
                "started": facts.session.started,
                "typed": typed_name,
                "skeleton": write_skeleton(directory, facts, arguments.split_chars),
                "tokens": cost,
            }
        )
    (directory / "manifest.json").write_text(json.dumps(exported, indent=2) + "\n", encoding="utf-8")
    print(f"exported {len(exported)} sessions, about {spent} tokens, to {directory}")
    if left_out:
        print(f"left out by --budget-tokens {arguments.budget_tokens}: {' '.join(left_out)}")
    return 0


def command_repeats(arguments: argparse.Namespace) -> int:
    arguments.min_person = 0
    arguments.include_mined = True
    sessions_by_text = {}
    for facts in selected_facts(arguments):
        for block in facts.person:
            key = normalize(typed_text(block.text)).lower()
            if key:
                sessions_by_text.setdefault(key, set()).add(facts.session.identifier)
    repeated = sorted(
        ((len(sessions), text) for text, sessions in sessions_by_text.items() if len(sessions) >= arguments.min),
        reverse=True,
    )
    for count, text in repeated:
        print(f"{count:3d} sessions  {truncate(text, REPEAT_TEXT_CHARS)}")
    print(f"\n{len(repeated)} prompts typed in {arguments.min} or more sessions")
    return 0


def roots_of(arguments: argparse.Namespace) -> list:
    return [Path(root) for root in arguments.archive] if arguments.archive else archive_roots()


def find_session(prefix: str, roots: list, extra: list, cache: dict) -> Optional[Session]:
    if prefix in cache:
        return cache[prefix]
    path = next((path for path in extra if path.stem.startswith(prefix)), None) or session_file(prefix, roots)
    cache[prefix] = load_session(path) if path else None
    return cache[prefix]


def quote_in(text: str, quote: str) -> bool:
    needle = normalize(quote)
    return needle in normalize(text) or needle in normalize(mask(text))


def pointed_records(evidence: Evidence, archive: list, extra: list, cache: dict) -> list:
    if evidence.pointer == "-":
        sessions = [find_session(path.stem, archive, extra, cache) for path in extra]
        return [record for session in sessions if session for record in session.records]
    session_prefix, _, uuid_prefix = evidence.pointer.partition(":")
    session = find_session(session_prefix, archive, extra, cache)
    record = session.record(uuid_prefix) if session and uuid_prefix else None
    return [record] if record else []


def evidence_problem(evidence: Evidence, archive: list, extra: list, cache: dict) -> str:
    if len(normalize(evidence.quote)) < MINIMUM_QUOTE_CHARS:
        return f"quote shorter than {MINIMUM_QUOTE_CHARS} characters"
    records = [record for record in pointed_records(evidence, archive, extra, cache) if evidence.kind in record_kinds(record)]
    if not records:
        return f"no {evidence.kind} record at {evidence.pointer}"
    if not any(quote_in(record_text(record, evidence.kind), evidence.quote) for record in records):
        return f"quote not found in {evidence.kind} record {evidence.pointer}"
    return ""


def item_verdict(item: Item, archive: list, extra: list, cache: dict) -> tuple:
    evidence = item.evidence
    if item.kind == "OPEN" or item.verification == "OPEN":
        return "KEEP", ""
    if not evidence:
        return "REJECT", "no evidence line"
    for entry in evidence:
        problem = evidence_problem(entry, archive, extra, cache)
        if problem:
            return "REJECT", problem
    kinds = {entry.kind for entry in evidence}
    if item.kind in PERSON_ONLY_TYPES and "user" not in kinds:
        return "REJECT", f"{item.kind} needs evidence the person typed"
    if item.verification == "VERIFIED" and "result" not in kinds:
        return "DOWNGRADE", "no tool result shows it"
    return "KEEP", ""


def digest_segments(text: str) -> list:
    segments = [[]]
    for line in text.splitlines():
        if line.startswith("### ") or line.startswith("## "):
            segments.append([])
        segments[-1].append(line)
    return [segment for segment in segments if segment]


def as_item(segment: list) -> Optional[Item]:
    match = ITEM_HEADING_PATTERN.match(segment[0])
    return Item(lines=segment, kind=match.group(1), title=match.group(2).strip()) if match else None


def downgraded(lines: list, reason: str) -> list:
    rewritten = [line.replace("[VERIFIED]", "[ASSERTED]") if "**Verification:**" in line else line for line in lines]
    return rewritten + [f"- **Verify note:** downgraded from VERIFIED: {reason}", ""]


def verify_digest(path: Path, arguments: argparse.Namespace, cache: dict) -> tuple:
    kept = []
    rejected = []
    counts = Counter()
    for segment in digest_segments(path.read_text(encoding="utf-8")):
        item = as_item(segment)
        if item is None:
            kept.extend(segment)
            continue
        verdict, reason = item_verdict(item, roots_of(arguments), arguments.session, cache)
        counts[verdict] += 1
        if verdict != "KEEP":
            print(f"{path.name}: {verdict:9s} [{item.kind}] {item.title} ({reason})")
        if verdict == "REJECT":
            rejected.append(f"- [{item.kind}] {item.title} ({reason})")
        else:
            kept.extend(downgraded(segment, reason) if verdict == "DOWNGRADE" else segment)
    if arguments.write and (rejected or counts["DOWNGRADE"]):
        tail = ["", "## Rejected by verify", *rejected] if rejected else []
        path.write_text("\n".join(kept + tail) + "\n", encoding="utf-8")
    return counts, rejected


def command_verify(arguments: argparse.Namespace) -> int:
    cache = {}
    total = Counter()
    for digest in arguments.digests:
        counts, _ = verify_digest(digest, arguments, cache)
        total.update(counts)
    print(f"verify: {total['KEEP']} kept, {total['DOWNGRADE']} downgraded, {total['REJECT']} rejected")
    return 1 if total["REJECT"] else 0


def command_show(arguments: argparse.Namespace) -> int:
    session = find_session(arguments.session_prefix, roots_of(arguments), [], {})
    record = session.record(arguments.uuid_prefix) if session else None
    if record is None:
        print(f"harvest: no record {arguments.session_prefix}:{arguments.uuid_prefix}", file=sys.stderr)
        return 1
    kind = record_kinds(record)[0]
    print(f"[{str(record.get('timestamp') or '')[:16]} {kind} {record.get('uuid')}]")
    print(truncate(mask(record_text(record, kind)).strip(), arguments.chars))
    return 0


def holds_typed_text(path: Path, text: str) -> bool:
    wanted_text = normalize(text).lower()
    return any(wanted_text in normalize(typed_text(block.text)).lower() for block in person_blocks(load_session(path)))


def command_current(arguments: argparse.Namespace) -> int:
    prefixes = archive_directory_prefixes(Path(arguments.project))
    candidates = [path for path in session_files(roots_of(arguments)) if path.parent.name.startswith(prefixes)]
    newest_first = sorted(candidates, key=lambda path: path.stat().st_mtime, reverse=True)
    found = next((path for path in newest_first if holds_typed_text(path, arguments.containing)), None)
    if found is None:
        print(f"harvest: no session of {arguments.project} holds a typed message with that text", file=sys.stderr)
        return 1
    print(found)
    return 0


def tracked_markdown(repository: Path) -> list:
    listed = subprocess.run(
        ["git", "-C", str(repository), "ls-files", "*.md", "*.mdx"], capture_output=True, text=True, check=False
    )
    if listed.returncode == 0 and listed.stdout.strip():
        return [repository / line for line in listed.stdout.splitlines()]
    return sorted(path for path in repository.rglob("*.md") if ".git" not in path.parts and "node_modules" not in path.parts)


def headings(path: Path) -> tuple:
    title = ""
    sections = []
    fenced = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif fenced:
            continue
        elif line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            sections.append(line[3:].strip())
    return title, sections


def command_inventory(arguments: argparse.Namespace) -> int:
    repository = Path(arguments.repo)
    files = [path for path in tracked_markdown(repository) if path.is_file()]
    for path in files:
        title, sections = headings(path)
        shown = " | ".join(sections[:INVENTORY_HEADINGS])
        more = f" | +{len(sections) - INVENTORY_HEADINGS} more" if len(sections) > INVENTORY_HEADINGS else ""
        print(f"{path.relative_to(repository)} :: {title} :: {shown}{more}")
    print(f"\n{len(files)} markdown files")
    return 0


def command_mark(arguments: argparse.Namespace) -> int:
    ledger = arguments.ledger or default_ledger(Path(arguments.project))
    manifest = json.loads(Path(arguments.manifest).read_text(encoding="utf-8"))
    for entry in manifest:
        append_ledger(ledger, {"kind": "session", "id": entry["id"], "size": entry["size"]})
    print(f"marked {len(manifest)} sessions as mined in {ledger}")
    return 0


def fingerprint(title: str) -> str:
    return hashlib.sha1(normalize(title).lower().encode("utf-8")).hexdigest()[:12]


def command_decide(arguments: argparse.Namespace) -> int:
    ledger = arguments.ledger or default_ledger(Path(arguments.project))
    append_ledger(
        ledger,
        {
            "kind": "decision",
            "verdict": arguments.verdict,
            "title": arguments.title,
            "fingerprint": fingerprint(arguments.title),
            "reason": arguments.reason or "",
        },
    )
    print(f"recorded {arguments.verdict}: {arguments.title}")
    return 0


def command_decisions(arguments: argparse.Namespace) -> int:
    ledger = read_ledger(arguments.ledger or default_ledger(Path(arguments.project)))
    decisions = [entry for entry in ledger if entry.get("kind") == "decision"]
    for entry in sorted(decisions, key=lambda entry: entry.get("verdict") != "rejected"):
        reason = f" ({entry['reason']})" if entry.get("reason") else ""
        print(f"{entry['verdict']:9s} {entry['at'][:10]}  {entry['title']}{reason}")
    print(f"\n{len(decisions)} decisions")
    return 0


def add_selection(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("sessions", nargs="*", help="session id prefixes; overrides the other filters")
    parser.add_argument("--since", help="only sessions modified on or after this YYYY-MM-DD date")
    parser.add_argument("--min-person", type=int, default=DEFAULT_MINIMUM_PERSON_MESSAGES, help="skip sessions with fewer typed messages")
    parser.add_argument("--include-mined", action="store_true", help="also list sessions the ledger marks as mined")
    parser.add_argument("--all-projects", action="store_true", help="do not restrict to sessions that ran inside --project")


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--archive", action="append", help="directory holding <project>/<session>.jsonl; repeatable; default is every Claude config directory under the home directory")
    parser.add_argument("--project", default=os.getcwd(), help="repository the sessions must have run in and the knowledge lands in")
    parser.add_argument("--ledger", type=Path, help="state file; default is per project under the XDG state directory")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list", help="rank sessions by harvest signals and estimate their size")
    add_common(listing)
    add_selection(listing)
    listing.set_defaults(run=command_list)

    export = commands.add_parser("export", help="write the typed layer and the skeleton of each selected session")
    add_common(export)
    add_selection(export)
    export.add_argument("--out", required=True, help="directory for the exports and manifest.json")
    export.add_argument("--budget-tokens", type=int, default=DEFAULT_BUDGET_TOKENS, help="stop adding sessions past this estimate")
    export.add_argument("--split-chars", type=int, default=DEFAULT_SPLIT_CHARS, help="split a skeleton into parts of about this size")
    export.set_defaults(run=command_export)

    repeats = commands.add_parser("repeats", help="prompts typed in several sessions: candidates for a skill or a command")
    add_common(repeats)
    add_selection(repeats)
    repeats.add_argument("--min", type=int, default=DEFAULT_REPEAT_THRESHOLD, help="sessions a prompt must appear in")
    repeats.set_defaults(run=command_repeats)

    verify = commands.add_parser("verify", help="check every evidence quote of a digest against the transcript")
    add_common(verify)
    verify.add_argument("digests", nargs="+", type=Path)
    verify.add_argument("--session", action="append", type=Path, default=[], help="transcript to search for evidence with pointer -")
    verify.add_argument("--write", action="store_true", help="downgrade and remove failing items in place")
    verify.set_defaults(run=command_verify)

    show = commands.add_parser("show", help="print one transcript record, masked")
    add_common(show)
    show.add_argument("session_prefix")
    show.add_argument("uuid_prefix")
    show.add_argument("--chars", type=int, default=DEFAULT_SHOW_CHARS)
    show.set_defaults(run=command_show)

    current = commands.add_parser("current", help="path of the session in which the person typed the given text")
    add_common(current)
    current.add_argument("containing", help="a distinctive sentence the person typed in that session")
    current.set_defaults(run=command_current)

    inventory = commands.add_parser("inventory", help="every markdown file of a repository with its headings")
    inventory.add_argument("--repo", default=os.getcwd())
    inventory.set_defaults(run=command_inventory)

    mark = commands.add_parser("mark", help="record the sessions of an export manifest as mined")
    add_common(mark)
    mark.add_argument("manifest")
    mark.set_defaults(run=command_mark)

    decide = commands.add_parser("decide", help="record that a proposed item was accepted or rejected")
    add_common(decide)
    decide.add_argument("verdict", choices=("accepted", "rejected"))
    decide.add_argument("title")
    decide.add_argument("--reason")
    decide.set_defaults(run=command_decide)

    decisions = commands.add_parser("decisions", help="print earlier accept and reject decisions")
    add_common(decisions)
    decisions.set_defaults(run=command_decisions)
    return parser


def main(argv: list) -> int:
    arguments = build_parser().parse_args(argv)
    return arguments.run(arguments)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
