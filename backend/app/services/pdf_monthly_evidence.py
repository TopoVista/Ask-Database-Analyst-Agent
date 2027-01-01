"""Conservative, page-cited parser for explicitly labeled monthly PDF targets.

Extracts only normalized selectable-text lines and exact ISO month rows.
Unknown layouts are not inferred. No providers or database access.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import re
from uuid import UUID

_HEADER = re.compile(r"^Monthly targets:\s*([^()]{1,100}?)\s*\(([A-Za-z%]{1,16})\)\s*$", re.I)
_ROW = re.compile(r"^([0-9]{4}-(?:0[1-9]|1[0-2]))\s*\|\s*(-?(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?)$")
_ROW_HINT = re.compile(r"^\s*(?:[0-9]{4}[-/][0-9]{1,2}\b|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", re.I)
_NON_TARGET = re.compile(r"^(?:actuals?|observed results?|results?|notes?|policy|policies|constraints?|risks?|forecast(?:s|ing)?|operational commentary)\s*:?$", re.I)
_SCALE = re.compile(r"\b(?:thousands?|millions?|billions?|crores?|lakhs?)\b", re.I)
_UNITS = {"USD", "EUR", "INR", "GBP", "JPY", "CAD", "AUD", "CHF", "SGD", "%", "percent", "count", "orders", "customers", "users", "transactions"}
_COUNTS = {"count", "orders", "customers", "users", "transactions"}


@dataclass(frozen=True)
class Citation:
    document_id: UUID
    content_hash: str
    page_number: int
    line_number: int
    excerpt: str
    extraction_method: str


@dataclass(frozen=True)
class TargetRow:
    month: str
    value: Decimal
    citation: Citation


@dataclass(frozen=True)
class SourcePage:
    page_number: int
    text: str
    extraction_method: str


@dataclass(frozen=True)
class Candidate:
    document_id: UUID
    content_hash: str
    state: str
    metric: str | None
    unit: str | None
    targets: tuple[TargetRow, ...]
    context_citations: tuple[Citation, ...]
    issues: tuple[str, ...]

    def mapping_rows(self):
        if self.state != "ready_for_mapping" or self.issues:
            raise ValueError("PDF target evidence needs clarification.")
        return self.targets

    def digest(self):
        def citation(c):
            if c.document_id != self.document_id or c.content_hash != self.content_hash or c.page_number < 1 or c.line_number < 1:
                raise ValueError("Invalid source citation identity.")
            return [str(c.document_id), c.content_hash, c.page_number, c.line_number, c.excerpt, c.extraction_method]
        return hashlib.sha256(json.dumps([str(self.document_id), self.content_hash, self.metric, self.unit,
            [citation(c) for c in self.context_citations],
            [[r.month, str(r.value), citation(r.citation)] for r in self.mapping_rows()]],
            ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def extract_monthly_targets(document_id: UUID, content_hash: str, pages: list[SourcePage]) -> Candidate:
    if not isinstance(document_id, UUID) or not re.fullmatch(r"[0-9a-f]{64}", content_hash):
        raise ValueError("Invalid document identity.")
    issues = []
    rows = []
    context = []
    metric = unit = None
    active = False
    terminated = False
    known_non_target = False
    preceding_scale = False
    if (not pages or len(pages) > 100 or sum(len(p.text) for p in pages) > 500000
            or any(p.page_number != i or p.extraction_method != "pypdf_text" for i,p in enumerate(pages, 1))):
        return Candidate(document_id, content_hash, "needs_clarification", None, None, (), (), ("Incomplete selectable-text extraction.",))
    for page in pages:
        for line_num, line in enumerate(page.text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            if len(line) > 512:
                if active:
                    issues.append("Oversized target section line.")
                continue
            c = Citation(document_id, content_hash, page.page_number, line_num, line, page.extraction_method)
            header = _HEADER.fullmatch(line)
            if header:
                if metric is not None:
                    issues.append("Multiple target sections require clarification.")
                    continue
                metric, raw_unit = header.groups()
                if preceding_scale:
                    issues.append("Ambiguous report-wide scale before target heading.")
                unit = raw_unit.upper() if raw_unit.upper() in _UNITS else raw_unit.lower()
                if unit not in _UNITS or _SCALE.search(metric):
                    issues.append("Unsupported metric unit or scale.")
                context.append(c)
                active = True
                continue
            if line.lower().startswith("monthly targets"):
                issues.append("Unsupported target heading.")
            if not active:
                if metric is None and _SCALE.search(line):
                    preceding_scale = True
                if terminated and not known_non_target and _ROW_HINT.search(line):
                    issues.append("Possible target row after an ambiguous interruption.")
                if terminated and _SCALE.search(line):
                    issues.append("Ambiguous target scale.")
                continue
            if _SCALE.search(line) or re.match(r"^(?:currency|unit|year|metric|amounts?)\s*:", line, re.I):
                issues.append("Ambiguous target metadata or scale.")
                continue
            if re.fullmatch(r"Month\s*\|\s*Target(?:\s*\([^()]+\))?", line, re.I):
                if "(" in line and line.rsplit("(", 1)[1][:-1].casefold() != unit.casefold():
                    issues.append("Conflicting target column unit.")
                context.append(c)
                continue
            row = _ROW.fullmatch(line)
            if row:
                month, amount = row.groups()
                value = Decimal(amount)
                if month.startswith("0000") or abs(value) > Decimal("1000000000000") or (
                        unit in _COUNTS and (value < 0 or value != value.to_integral_value())):
                    issues.append("Invalid bounded target amount or period.")
                elif any(r.month == month for r in rows):
                    issues.append("Duplicate target month.")
                elif len(rows) >= 120:
                    issues.append("Too many target rows.")
                else:
                    rows.append(TargetRow(month, value, c))
                continue
            if _ROW_HINT.search(line):
                issues.append("Unsupported monthly target row format.")
                continue
            active = False
            terminated = True
            known_non_target = bool(_NON_TARGET.fullmatch(line))
            if not known_non_target:
                issues.append("Ambiguous target section interruption.")
    state = "ready_for_mapping" if metric and rows and not issues else ("needs_clarification" if metric or issues else "unsupported_layout")
    return Candidate(document_id, content_hash, state, metric, unit,
        tuple(sorted(rows, key=lambda r:r.month)) if state == "ready_for_mapping" else (),
        tuple(context), tuple(dict.fromkeys(issues)))
