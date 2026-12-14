#!/usr/bin/env python3
"""Replace credentials in transcript text before anything is written or shown."""

from __future__ import annotations

import re

REDACTED = "<REDACTED>"

SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL),
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bhv[sb]\.[A-Za-z0-9_-]{20,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
)
BEARER_PATTERN = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{20,}")
LABELLED_SECRET_PATTERN = re.compile(
    r"(?i)\b((?:password|passwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret)\b\"?\s*[:=]\s*\"?)([^\s\"',;<]{8,})"
)
URL_CREDENTIAL_PATTERN = re.compile(r"(://)[^/\s:@]+:[^/\s:@]+@")


def mask(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(REDACTED, text)
    text = BEARER_PATTERN.sub(rf"\1{REDACTED}", text)
    text = LABELLED_SECRET_PATTERN.sub(rf"\1{REDACTED}", text)
    return URL_CREDENTIAL_PATTERN.sub(rf"\1{REDACTED}@", text)
