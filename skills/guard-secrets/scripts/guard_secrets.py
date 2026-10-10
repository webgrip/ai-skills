#!/usr/bin/env python3
"""PreToolUse hook (Claude Code twin of opencode/plugins/guard-secrets.js).

Blocks a plaintext-secret leak before an Edit/Write/MultiEdit runs:
  1. never create decrypted secret artifacts (a file name containing "decrypted")
  2. a *.sops.yaml / *.sops.yml write must contain SOPS ciphertext (ENC[)
  3. gitleaks, on PATH or through mise, scans the new content, and a finding blocks;
     the scan honours the repository's own .gitleaks.toml so its allowlist
     (test fixtures, published test vectors) applies

Blocking = exit 2 with a reason on stderr (Claude Code's deny contract, the
analogue of the opencode plugin's throw). gitleaks runs with its own exit code
for findings (LEAKS_FOUND_EXIT_CODE). A missing gitleaks, a timeout, or any
other exit status is a scanner failure, not a finding: the hook warns on
stderr and allows the write. Malformed input also allows. The hook fails open
on its own errors because it is a same-machine guard, not a security boundary;
MR review is that. Content is taken from whichever field the tool provides
(Write: content; Edit: new_string; MultiEdit: each edit's new_string).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

LEAKS_FOUND_EXIT_CODE = 10
SCAN_TIMEOUT_SECONDS = 30
COMPLIANT_PATH = (
    "Reference the value instead of writing it: follow the repo's own secrets convention "
    "where it documents one, else keep the value in the vault and read it with an "
    "ExternalSecret (SOPS only at the floor), wired by existingSecret/envFromSecret."
)


def gitleaks_path():
    found = shutil.which("gitleaks")
    if found or not shutil.which("mise"):
        return found
    try:
        resolved = subprocess.run(["mise", "which", "gitleaks"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError:
        return None
    if resolved.returncode != 0:
        return None
    return resolved.stdout.strip() or None


def repo_config(path: str):
    """The repository root above `path` and its .gitleaks.toml, if any."""
    directory = os.path.dirname(os.path.abspath(path))
    while True:
        config = os.path.join(directory, ".gitleaks.toml")
        if os.path.isfile(config):
            return directory, config
        if os.path.exists(os.path.join(directory, ".git")):
            return directory, None
        parent = os.path.dirname(directory)
        if parent == directory:
            return None, None
        directory = parent


def scan_target(path: str, root):
    """Where the content is written for scanning: its path inside the repository, so path allowlists match."""
    if root:
        relative = os.path.relpath(os.path.abspath(path), root)
        if not relative.startswith(".."):
            return relative
    return os.path.basename(path) or "content.txt"


def deny(message: str) -> None:
    print(f"BLOCKED: {message}", file=sys.stderr)
    sys.exit(2)


def warn(message: str) -> None:
    print(f"guard-secrets: {message}", file=sys.stderr)


def read_tool_input() -> dict:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return {}
    tool_input = event.get("tool_input") if isinstance(event, dict) else None
    return tool_input if isinstance(tool_input, dict) else {}


def written_content(tool_input: dict) -> str:
    parts = [tool_input.get("content"), tool_input.get("new_string")]
    parts += [edit.get("new_string") for edit in tool_input.get("edits") or [] if isinstance(edit, dict)]
    return "\n".join(part for part in parts if isinstance(part, str) and part)


def refuse_decrypted_artifact(base: str) -> None:
    if "decrypted" in base:
        deny(
            f"refusing to write a decrypted secret artifact ({base}). Plaintext secrets never "
            "touch disk: the value stays in the vault, or at the floor in an encrypted *.sops.yaml."
        )


def refuse_plaintext_sops(base: str, content: str) -> None:
    if base.endswith((".sops.yaml", ".sops.yml")) and content and "ENC[" not in content:
        deny(f"{base} is a SOPS file but the content isn't encrypted. Edit plaintext elsewhere, then 'sops --encrypt'.")


def gitleaks_exit_code(gitleaks: str, path: str, content: str) -> int:
    root, config = repo_config(path)
    with tempfile.TemporaryDirectory(prefix="guard-secrets-") as scratch:
        target = os.path.join(scratch, scan_target(path, root))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)
        command = [
            gitleaks, "detect", "--no-banner", "--no-git", "--redact",
            "--exit-code", str(LEAKS_FOUND_EXIT_CODE), "-s", scratch,
        ]
        if config:
            command += ["--config", config]
        return subprocess.run(command, capture_output=True, timeout=SCAN_TIMEOUT_SECONDS).returncode


def scan_plaintext(path: str, content: str) -> None:
    base = os.path.basename(path)
    gitleaks = gitleaks_path()
    if not gitleaks:
        warn("gitleaks not on PATH or in mise; plaintext scan skipped. Pin it in .mise.toml.")
        return
    try:
        exit_code = gitleaks_exit_code(gitleaks, path, content)
    except (OSError, subprocess.SubprocessError) as error:
        warn(f"gitleaks could not run ({error}); plaintext scan skipped.")
        return
    if exit_code == LEAKS_FOUND_EXIT_CODE:
        deny(f"gitleaks flagged a likely plaintext secret in {base}. {COMPLIANT_PATH}")
    if exit_code != 0:
        warn(
            f"gitleaks exited {exit_code} without a finding; plaintext scan skipped. "
            "Run 'gitleaks version' by hand to see why."
        )


def main() -> None:
    tool_input = read_tool_input()
    path = tool_input.get("file_path") or tool_input.get("path") or ""
    if not isinstance(path, str) or not path:
        return
    base = os.path.basename(path)
    content = written_content(tool_input)
    refuse_decrypted_artifact(base)
    refuse_plaintext_sops(base, content)
    if content:
        scan_plaintext(path, content)


if __name__ == "__main__":
    main()
