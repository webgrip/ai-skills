#!/usr/bin/env python3
"""Read Claude Code session transcripts: what a person typed, what failed, what a record says."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Optional

from dump_transcript import content_parts, message_content, normalize, report_key, text_of, tool_result_text
from masking import mask

CONVERSATION_MARKERS = (
    '"type":"user"',
    '"type": "user"',
    '"type":"assistant"',
    '"type": "assistant"',
    '"type":"summary"',
    '"type": "summary"',
    "queue-operation",
    "queued_command",
)
DROPPED_WRAPPERS = (
    "system-reminder",
    "browser_instruction",
    "ide_opened_file",
    "ide_selection",
    "local-command-stdout",
    "local-command-stderr",
    "local-command-caveat",
    "bash-stdout",
    "bash-stderr",
    "command-message",
    "task-notification",
    "agent-message",
)
READ_ONLY_TOOLS = ("Read", "Grep", "Glob", "WebFetch", "WebSearch", "ToolSearch")
SALIENT_INPUT_FIELDS = ("command", "file_path", "path", "url", "query", "pattern", "description", "prompt", "skill")
DENIAL_MARKERS = ("permission", "denied", "doesn't want to proceed", "user rejected", "blocked")
UUID_LABEL_CHARS = 8
CONTEXT_TAIL_CHARS = 300
ASSISTANT_TEXT_CHARS = 2000
SUMMARY_CHARS = 6000
REPORT_CHARS = 1200
CALL_CHARS = 90
TYPED_IN_SKELETON_CHARS = 3000
ERROR_CALL_CHARS = 300
ERROR_TEXT_CHARS = 400
FIX_RESULT_CHARS = 200
COLLAPSED_ARGUMENTS = 4
ERROR_HEAD_CHARS = 60
CHARS_PER_TOKEN = 4

PASTED_PATTERN = re.compile(r"<pasted_content\b[^>]*>(.*?)</pasted_content>", re.DOTALL)
COMMAND_NAME_PATTERN = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
COMMAND_ARGS_PATTERN = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
BASH_INPUT_PATTERN = re.compile(r"<bash-input>(.*?)</bash-input>", re.DOTALL)
WRAPPER_PATTERNS = tuple(
    re.compile(rf"<{name}\b[^>]*>.*?</{name}>", re.DOTALL) for name in DROPPED_WRAPPERS
)


@dataclass
class Block:
    timestamp: str
    role: str
    uuid: str
    text: str

    def render(self) -> str:
        label = " ".join(part for part in (self.timestamp, self.role, self.uuid[:UUID_LABEL_CHARS]) if part)
        return f"[{label}] {self.text}"


@dataclass
class ToolResult:
    uuid: str
    failed: bool
    text: str

    @property
    def denied(self) -> bool:
        head = self.text[:ERROR_TEXT_CHARS].lower()
        return self.failed and any(marker in head for marker in DENIAL_MARKERS)


@dataclass
class ToolCall:
    name: str
    argument: str
    result: Optional[ToolResult]

    @property
    def outcome(self) -> str:
        if self.result is None:
            return "no result"
        if self.result.denied:
            return "DENIED"
        return "ERROR" if self.result.failed else "ok"


@dataclass
class Session:
    path: Path
    records: list = field(default_factory=list)

    @property
    def identifier(self) -> str:
        return self.path.stem

    def first(self, key: str) -> str:
        return next((str(record[key]) for record in self.records if record.get(key)), "")

    @property
    def working_directory(self) -> str:
        return self.first("cwd")

    @property
    def started(self) -> str:
        return self.first("timestamp")[:16]

    def record(self, uuid_prefix: str) -> Optional[dict]:
        return next(
            (record for record in self.records if str(record.get("uuid", "")).startswith(uuid_prefix)),
            None,
        )


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit]} [+{len(text) - limit} chars]"


def estimated_tokens(characters: int) -> int:
    return characters // CHARS_PER_TOKEN


def archive_roots() -> list:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    candidates = ([Path(configured)] if configured else []) + [Path.home() / ".claude"] + sorted(Path.home().glob(".claude-*"))
    roots = []
    for candidate in candidates:
        projects = (candidate / "projects").resolve()
        if projects.is_dir() and projects not in roots:
            roots.append(projects)
    return roots


def conversation_records(path: Path) -> list:
    records = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if not any(marker in line for marker in CONVERSATION_MARKERS):
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                records.append(record)
    return records


def load_session(path: Path) -> Session:
    return Session(path=path, records=conversation_records(path))


def session_files(roots: list) -> Iterator[Path]:
    for root in roots:
        if root.is_dir():
            yield from sorted(root.glob("*/*.jsonl"))


def session_file(prefix: str, roots: list) -> Optional[Path]:
    return next((path for root in roots for path in sorted(root.glob(f"*/{prefix}*.jsonl"))), None)


def inside(directory: str, project: Path) -> bool:
    if not directory:
        return False
    try:
        Path(directory).resolve().relative_to(project.resolve())
    except ValueError:
        return False
    return True


def subagent_file_count(path: Path) -> int:
    directory = path.with_suffix("") / "subagents"
    return len(list(directory.glob("*.jsonl"))) if directory.is_dir() else 0


def has_tool_result(record: dict) -> bool:
    return any(part.get("type") == "tool_result" for part in content_parts(message_content(record)))


def marks_origin(records: list) -> bool:
    return any(isinstance(record.get("origin"), dict) and record["origin"].get("kind") == "human" for record in records)


def typed_by_person(record: dict, origin_marked: bool) -> bool:
    if record.get("type") != "user":
        return False
    if record.get("isMeta") or record.get("isSidechain") or record.get("isCompactSummary"):
        return False
    if origin_marked:
        origin = record.get("origin")
        return isinstance(origin, dict) and origin.get("kind") == "human"
    return not has_tool_result(record) and report_key(text_of(message_content(record))) is None


def person_text(raw: str) -> str:
    text = PASTED_PATTERN.sub(lambda match: f"[pasted content, {len(match.group(1))} chars]", raw)
    command = COMMAND_NAME_PATTERN.search(text)
    arguments = COMMAND_ARGS_PATTERN.search(text)
    text = COMMAND_NAME_PATTERN.sub("", COMMAND_ARGS_PATTERN.sub("", text))
    text = BASH_INPUT_PATTERN.sub(lambda match: f"! {match.group(1).strip()}", text)
    for pattern in WRAPPER_PATTERNS:
        text = pattern.sub("", text)
    if command:
        text = f"{command.group(1).strip()} {arguments.group(1).strip() if arguments else ''} {text}"
    return mask(text.strip())


def assistant_text(record: dict) -> str:
    return "\n".join(
        part.get("text", "") for part in content_parts(message_content(record)) if part.get("type") == "text"
    ).strip()


def answered_questions(record: dict) -> str:
    result = record.get("toolUseResult")
    answers = result.get("answers") if isinstance(result, dict) else None
    if not isinstance(answers, dict):
        return ""
    return "; ".join(f"{question} => {answer}" for question, answer in answers.items())


def queued_person_text(record: dict) -> str:
    attachment = record.get("attachment") if isinstance(record.get("attachment"), dict) else {}
    origin = attachment.get("origin") if isinstance(attachment.get("origin"), dict) else {}
    if attachment.get("type") != "queued_command" or origin.get("kind") != "human":
        return ""
    return text_of(attachment.get("prompt"))


def person_blocks(session: Session) -> list:
    origin_marked = marks_origin(session.records)
    blocks = []
    seen = set()
    previous_assistant = ""
    for record in session.records:
        stamp = str(record.get("timestamp") or "")[:16]
        uuid = str(record.get("uuid") or "")
        if record.get("type") == "assistant" and not record.get("isSidechain"):
            previous_assistant = assistant_text(record) or previous_assistant
            continue
        answers = answered_questions(record)
        if answers:
            blocks.append(Block(stamp, "ANSWER", uuid, mask(answers)))
            continue
        queued = queued_person_text(record)
        text = person_text(queued or text_of(message_content(record))) if queued or typed_by_person(record, origin_marked) else ""
        key = normalize(text)
        if not key or key in seen:
            continue
        seen.add(key)
        context = normalize(mask(previous_assistant))[-CONTEXT_TAIL_CHARS:]
        suffix = f"\n  (replying to: ...{context})" if context else ""
        blocks.append(Block(stamp, "QUEUED" if queued else "USER", uuid, text + suffix))
        previous_assistant = ""
    return blocks


def tool_results(records: list) -> dict:
    results = {}
    for record in records:
        if record.get("type") != "user":
            continue
        for part in content_parts(message_content(record)):
            if part.get("type") == "tool_result" and part.get("tool_use_id"):
                results[part["tool_use_id"]] = ToolResult(
                    uuid=str(record.get("uuid") or ""),
                    failed=bool(part.get("is_error")),
                    text=tool_result_text(part),
                )
    return results


def salient_argument(tool_input: object) -> str:
    if not isinstance(tool_input, dict):
        return ""
    value = next((str(tool_input[key]) for key in SALIENT_INPUT_FIELDS if tool_input.get(key)), "")
    return normalize(value or json.dumps(tool_input, ensure_ascii=False))


def tool_calls(record: dict, results: dict) -> list:
    return [
        ToolCall(str(part.get("name", "?")), salient_argument(part.get("input")), results.get(part.get("id")))
        for part in content_parts(message_content(record))
        if part.get("type") == "tool_use"
    ]


def pointer(call: ToolCall) -> str:
    return f" @{call.result.uuid[:UUID_LABEL_CHARS]}" if call.result and call.result.uuid else ""


def collapsed_lookups(calls: list) -> list:
    lines = []
    for name in READ_ONLY_TOOLS:
        group = [call for call in calls if call.name == name and call.outcome == "ok"]
        if not group:
            continue
        shown = ", ".join(truncate(call.argument, 60) for call in group[:COLLAPSED_ARGUMENTS])
        more = f", +{len(group) - COLLAPSED_ARGUMENTS} more" if len(group) > COLLAPSED_ARGUMENTS else ""
        lines.append(f"{len(group)}x {name} ({shown}{more}) -> ok")
    return lines


def acting_calls(calls: list) -> list:
    return [
        f"{call.name}: {truncate(mask(call.argument), CALL_CHARS)} -> {call.outcome}{pointer(call)}"
        for call in calls
        if not (call.name in READ_ONLY_TOOLS and call.outcome == "ok")
    ]


def failure_blocks(stamp: str, calls: list, failing: set) -> list:
    blocks = []
    for call in calls:
        if call.result is None:
            continue
        described = f"{call.name}: {truncate(mask(call.argument), ERROR_CALL_CHARS)}"
        if call.result.failed:
            role = "DENIED" if call.result.denied else "ERROR"
            failing.add(call.name)
            blocks.append(
                Block(stamp, role, call.result.uuid, f"{described} => {truncate(mask(normalize(call.result.text)), ERROR_TEXT_CHARS)}")
            )
        elif call.name in failing:
            failing.discard(call.name)
            blocks.append(
                Block(stamp, "FIXED", call.result.uuid, f"{described} => {truncate(mask(normalize(call.result.text)), FIX_RESULT_CHARS)}")
            )
    return blocks


def tool_blocks(stamp: str, calls: list, failing: set) -> list:
    if not calls:
        return []
    lines = collapsed_lookups(calls) + acting_calls(calls)
    summary = [Block(stamp, "TOOLS", "", "\n  ".join(lines))] if lines else []
    return summary + failure_blocks(stamp, calls, failing)


def report_text(record: dict) -> str:
    return text_of(record.get("content")) if record.get("type") == "queue-operation" else text_of(message_content(record))


def citable_report_keys(records: list) -> set:
    return {
        report_key(report_text(record))
        for record in records
        if record.get("type") == "user" and record.get("uuid") and not has_tool_result(record)
    } - {None}


def report_block(record: dict, seen_reports: set, citable: set) -> Optional[Block]:
    text = report_text(record)
    key = report_key(text)
    if key is None or key in seen_reports:
        return None
    if not record.get("uuid") and key in citable:
        return None
    seen_reports.add(key)
    return Block(str(record.get("timestamp") or "")[:16], "REPORT", str(record.get("uuid") or ""), truncate(mask(text.strip()), REPORT_CHARS))


def skeleton_blocks(session: Session) -> list:
    results = tool_results(session.records)
    person = {block.uuid: block for block in person_blocks(session) if block.uuid}
    citable = citable_report_keys(session.records)
    blocks = []
    pending = []
    failing = set()
    seen_reports = set()
    pending_stamp = ""

    def flush() -> None:
        blocks.extend(tool_blocks(pending_stamp, pending, failing))
        pending.clear()

    for record in session.records:
        if record.get("isSidechain"):
            continue
        stamp = str(record.get("timestamp") or "")[:16]
        uuid = str(record.get("uuid") or "")
        kind = record.get("type")
        if uuid in person:
            flush()
            typed = person[uuid]
            blocks.append(Block(typed.timestamp, typed.role, typed.uuid, truncate(typed.text, TYPED_IN_SKELETON_CHARS)))
        elif kind == "user" and record.get("isCompactSummary"):
            flush()
            blocks.append(Block(stamp, "SUMMARY", uuid, truncate(mask(text_of(message_content(record))), SUMMARY_CHARS)))
        elif kind in ("user", "queue-operation") and not has_tool_result(record):
            report = report_block(record, seen_reports, citable)
            if report:
                flush()
                blocks.append(report)
        elif kind == "assistant":
            text = assistant_text(record)
            if text:
                flush()
                blocks.append(Block(stamp, "ASSISTANT", uuid, truncate(mask(text), ASSISTANT_TEXT_CHARS)))
            calls = tool_calls(record, results)
            if calls:
                pending_stamp = pending_stamp if pending else stamp
                pending.extend(calls)
    flush()
    return blocks


def render(blocks: list) -> str:
    return "\n\n".join(block.render() for block in blocks) + ("\n" if blocks else "")


def error_head(text: str) -> str:
    return re.sub(r"\d+", "N", normalize(text))[:ERROR_HEAD_CHARS]


def input_values(tool_input: object) -> str:
    if isinstance(tool_input, dict):
        return "\n".join(str(value) for value in tool_input.values())
    return json.dumps(tool_input, ensure_ascii=False)


def call_inputs(record: dict) -> str:
    return "\n".join(
        f"{part.get('name', '?')}: {input_values(part.get('input'))}"
        for part in content_parts(message_content(record))
        if part.get("type") == "tool_use"
    )


def result_text(record: dict) -> str:
    parts = [tool_result_text(part) for part in content_parts(message_content(record)) if part.get("type") == "tool_result"]
    result = record.get("toolUseResult")
    if isinstance(result, dict) and not any(part.strip() for part in parts):
        parts.extend(str(result.get(key) or "") for key in ("stdout", "stderr"))
    return "\n".join(parts)


def record_text(record: dict, kind: str) -> str:
    if kind == "assistant":
        return "\n".join(text for text in (assistant_text(record), call_inputs(record)) if text)
    if kind == "result":
        return result_text(record)
    if kind == "report":
        return report_text(record)
    raw = queued_person_text(record) or text_of(message_content(record))
    return "\n".join((raw, person_text(raw), answered_questions(record)))


def record_kinds(record: dict) -> list:
    if record.get("type") == "assistant":
        return ["assistant"]
    if has_tool_result(record):
        return ["result", "user"] if answered_questions(record) else ["result"]
    if report_key(report_text(record)) is not None:
        return ["report"]
    return ["user"]
