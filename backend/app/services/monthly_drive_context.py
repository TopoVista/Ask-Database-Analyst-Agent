"""Exact, bounded date-linked Drive excerpts for deterministic monthly reviews."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.services.drive_text_source import DRIVE_DOC_MIME, MAX_TEXT_BYTES, MAX_TEXT_CHARS, DriveTextSelection
from app.specialists.monthly_business_review import _month_number

MAX_EXCERPTS = 12
MAX_PER_MONTH = 3
MAX_EXCERPT_CHARS = 280
# Date must lead a line, be explicitly year-qualified, and be followed by a
# separator plus text. Month names, ranges and inferred dates never match.
_DATED_LINE = re.compile(r"^\s*(\d{4}-(?:0[1-9]|1[0-2]))(?:-(\d{2}))?(?:[ \t]+|[ \t]*[:–—][ \t]*)(\S.*)$")
_ANY_DATE = re.compile(r"(?<!\d)\d{4}-(?:0[1-9]|1[0-2])(?:-\d{2})?(?!\d)")
_HASH = re.compile(r"^[0-9a-f]{64}$")


def build_monthly_drive_context(source: Any, selection: DriveTextSelection, start: str, end: str) -> dict[str, Any]:
    """Return only provenance and bounded quotations, never numeric inputs.

    The exact provider adapter already verified identity and the metadata
    version before and after read. Validate its typed contract again here.
    """
    if not isinstance(source, dict) or source.get("source_type") != "drive_document" or source.get("source_id") != f"gdrive:{selection.file_id}" or source.get("trust_boundary") != "untrusted_reference_data":
        raise ValueError("Drive content did not match the selected evidence source.")
    p = source.get("provenance")
    content = source.get("text")
    if not isinstance(p, dict) or not isinstance(content, str) or not content.strip() or len(content) > MAX_TEXT_CHARS:
        raise ValueError("Drive returned invalid or oversized contextual evidence.")
    if (p.get("file_id") != selection.file_id or p.get("name") != selection.expected_name or p.get("version") != selection.expected_version
            or p.get("mime_type") not in {"text/plain", DRIVE_DOC_MIME}
            or not isinstance(p.get("content_sha256"), str) or not _HASH.fullmatch(p["content_sha256"])
            or type(p.get("byte_count")) is not int or not 1 <= p["byte_count"] <= MAX_TEXT_BYTES
            or any(not isinstance(p.get(k), str) or not 1 <= len(p[k]) <= 64 for k in ("modified_time", "retrieved_at"))):
        raise ValueError("Drive provenance did not match the selected file version.")
    # Verify actual exact bytes (adapter strips an optional UTF-8 BOM before
    # decoding, so either original UTF-8 or BOM-prefixed form is possible).
    import hashlib
    raw = content.encode("utf-8")
    variants = (raw, b"\xef\xbb\xbf" + raw)
    if not any(len(candidate) == p["byte_count"] and hashlib.sha256(candidate).hexdigest() == p["content_sha256"] for candidate in variants):
        raise ValueError("Drive content did not match its byte receipt.")
    first, last = _month_number(start), _month_number(end)
    excerpts, per_month = [], {}
    eligible = 0
    for line_number, line in enumerate(content.splitlines(), 1):
        match = _DATED_LINE.fullmatch(line)
        if not match: continue
        month, day, detail = match.groups()
        try:
            index = _month_number(month)
            if day is not None: date.fromisoformat(f"{month}-{day}")
        except ValueError:
            continue
        # Ambiguous ranges / multiple dates must not be assigned one month.
        if _ANY_DATE.search(detail) or not first <= index <= last:
            continue
        eligible += 1
        if len(excerpts) >= MAX_EXCERPTS or per_month.get(month, 0) >= MAX_PER_MONTH: continue
        quote = line.strip()
        excerpts.append({"month": month, "line_number":line_number, "excerpt":quote[:MAX_EXCERPT_CHARS], "truncated":len(quote)>MAX_EXCERPT_CHARS})
        per_month[month] = per_month.get(month, 0) + 1
    return {"source_type":"drive_document", "source_id":source["source_id"],
            "status":"dated_excerpts" if excerpts else "no_dated_excerpts", "eligible_lines":eligible,
            "excerpts":excerpts, "omitted_lines":eligible-len(excerpts),
            "provenance": {k:p[k] for k in ("file_id", "name", "mime_type", "version", "modified_time", "content_sha256", "byte_count", "retrieved_at")},
            "interpretation":"Quoted, unverified document context only. Date co-occurrence does not establish causation; excerpts never alter actuals, targets or calculations."}
