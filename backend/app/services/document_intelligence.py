"""Structured, page-aware document intelligence pipeline.

Stages:
1. Authorization (workspace ownership verified by caller/service)
2. File validation (extension allowlist, magic bytes, filename sanitization, limits)
3. Content fingerprinting (SHA-256)
4. Parsing (PDF via pypdf, CSV/Parquet via DuckDB/PyArrow, JSON, plain text)
5. Page-level extraction & scanned/image-only detection
6. Section detection
7. Table extraction (marked heuristic for PDF text; exact for CSV/Parquet)
8. Document classification
9. BusinessContext extraction (deterministic core + optional bounded LLM refinement)
10. Evidence indexing (page-cited DocumentEvidence records)
11. Capability recommendation
12. User-visible readiness status
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path
from uuid import UUID, uuid4
from xml.etree import ElementTree

import duckdb
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.log_safety import safe_error
from app.models.investigation import Document, DocumentEvidence, DocumentPage
from app.models.user import User
from app.schemas.documents import (
    BusinessContextSchema,
    DocumentDetailRead,
    DocumentAnalysisResult,
    DocumentEvidenceRead,
    DocumentPageSchema,
    DocumentSectionSchema,
    DocumentSummaryRead,
    DocumentTableSchema,
    ReportedClaimSchema,
    SourceCitationSchema,
)

logger = structlog.get_logger(__name__)

MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARS = 250_000
MAX_TABLES_PER_DOC = 25
MAX_CLAIMS_PER_DOC = 40
PARSING_TIMEOUT_SECONDS = 15.0

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".csv", ".parquet", ".json", ".txt", ".md", ".sql"}
MAX_DOCX_ARCHIVE_ENTRIES = 400
MAX_DOCX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 100
_WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_WORD = {"w": _WORD_NAMESPACE}

_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(system\s+prompt|developer\s+message)\s*:", re.IGNORECASE),
    re.compile(r"<\|im_start\|>|<\|system\|>", re.IGNORECASE),
    re.compile(r"execute\s+(shell|command|drop\s+table|delete\s+from)", re.IGNORECASE),
    re.compile(r"override\s+(security|policy|authorization|permissions)", re.IGNORECASE),
]

_CLAIM_REGEX = re.compile(
    r"(?P<sentence>[^.\n]*?(?:\$|₹|€|£|USD|INR|EUR|%)?\s*-?\d[\d,]*(?:\.\d+)?\s*(?:%|percent|million|billion|k|M|B|orders|users|customers|rows|transactions)?[^.\n]*?\.)",
    re.IGNORECASE,
)
_PERCENT_OR_CURRENCY = re.compile(
    r"(?P<val>(?:\$|₹|€|£)\s*-?\d[\d,]*(?:\.\d+)?(?:\s*[kmbKMB])?|-?\d[\d,]*(?:\.\d+)?\s*%|\b(?:USD|INR|EUR|GBP)\s*-?\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_PERIOD_REGEX = re.compile(
    r"\b(Q[1-4]\s*20\d{2}|20\d{2}|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|MoM|YoY|QoQ|WoW|last\s+(?:month|quarter|week|year))\b",
    re.IGNORECASE,
)
_METRIC_KEYWORDS = [
    "revenue", "gmv", "arr", "mrr", "margin", "profit", "cost", "refund",
    "orders", "order volume", "conversion", "churn", "retention", "aov",
    "arpu", "ltv", "cac", "settlement", "payout", "latency", "error rate",
]


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails validation or security checks."""


def sanitize_filename(raw_name: str | None) -> str:
    name = Path(raw_name or "document.pdf").name.strip()
    name = re.sub(r"[^\w.\- ]+", "_", name)
    return name[:240] or "document.pdf"


def detect_file_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise DocumentValidationError(
            f"Unsupported file type '{ext or 'none'}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        )
    return {
        ".pdf": "pdf",
        ".docx": "docx",
        ".csv": "csv",
        ".parquet": "parquet",
        ".json": "json",
        ".txt": "text",
        ".md": "text",
        ".sql": "sql",
    }[ext]


def validate_magic_bytes(file_type: str, raw_bytes: bytes) -> None:
    if len(raw_bytes) < 20:
        raise DocumentValidationError("Uploaded file is empty or too small.")
    if file_type == "pdf":
        if not raw_bytes.lstrip().startswith(b"%PDF-"):
            raise DocumentValidationError("File signature does not match a valid PDF document.")
    elif file_type == "docx":
        if not raw_bytes.startswith(b"PK"):
            raise DocumentValidationError("File signature does not match a valid DOCX document.")
        _safe_docx_document_xml(raw_bytes)
    elif file_type == "parquet":
        if not raw_bytes.startswith(b"PAR1"):
            raise DocumentValidationError("File signature does not match a valid Parquet file.")
    elif file_type in {"csv", "json", "text", "sql"}:
        if b"\x00" in raw_bytes[:4096]:
            raise DocumentValidationError("Text/tabular file contains unexpected binary NUL bytes.")
        try:
            decoded = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentValidationError("File must be valid UTF-8 encoded text.") from exc
        if file_type == "json":
            try:
                json.loads(decoded)
            except json.JSONDecodeError as exc:
                raise DocumentValidationError(f"Invalid JSON document: {exc}") from exc


def _safe_docx_document_xml(raw_bytes: bytes) -> bytes:
    """Read only the DOCX main XML after bounded archive validation.

    DOCX is a ZIP container.  Uploaded archives are untrusted, so validate
    archive shape and decompression size before parsing its document text.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ARCHIVE_ENTRIES:
                raise DocumentValidationError("DOCX archive contains too many files.")
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(archive.namelist()):
                raise DocumentValidationError("DOCX archive is missing its required document content.")
            total_size = 0
            for entry in entries:
                if entry.is_dir():
                    continue
                if entry.flag_bits & 0x1:
                    raise DocumentValidationError("Encrypted DOCX files are not supported.")
                if entry.filename.startswith(("/", "\\")) or ".." in Path(entry.filename).parts:
                    raise DocumentValidationError("DOCX archive contains an unsafe file path.")
                total_size += entry.file_size
                if total_size > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise DocumentValidationError("DOCX archive expands beyond the allowed document limit.")
                if entry.compress_size and entry.file_size > entry.compress_size * MAX_DOCX_COMPRESSION_RATIO:
                    raise DocumentValidationError("DOCX archive has an unsafe compression ratio.")
            return archive.read("word/document.xml")
    except DocumentValidationError:
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise DocumentValidationError("Could not read the DOCX document archive.") from exc


def _docx_text(element: ElementTree.Element) -> str:
    """Extract Word text without evaluating embedded objects or external links."""
    parts: list[str] = []
    for node in element.iter():
        if node.tag == f"{{{_WORD_NAMESPACE}}}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{{{_WORD_NAMESPACE}}}tab":
            parts.append("\t")
        elif node.tag in {f"{{{_WORD_NAMESPACE}}}br", f"{{{_WORD_NAMESPACE}}}cr"}:
            parts.append("\n")
    return "".join(parts).strip()


def _extract_docx(
    raw_bytes: bytes,
) -> tuple[list[DocumentPageSchema], list[DocumentTableSchema], str, str, list[str]]:
    """Extract bounded DOCX paragraphs/tables with explicit page-boundary limits."""
    try:
        root = ElementTree.fromstring(_safe_docx_document_xml(raw_bytes))
    except ElementTree.ParseError as exc:
        raise DocumentValidationError("DOCX document XML is invalid.") from exc

    paragraphs = [_docx_text(paragraph) for paragraph in root.findall(".//w:p", _WORD)]
    text = "\n".join(paragraph for paragraph in paragraphs if paragraph)
    warnings = ["docx_page_boundaries_unavailable"]
    if len(text) > MAX_EXTRACTED_CHARS:
        text = text[:MAX_EXTRACTED_CHARS]
        warnings.append("document_text_budget_reached")

    tables: list[DocumentTableSchema] = []
    for index, table in enumerate(root.findall(".//w:tbl", _WORD)[:MAX_TABLES_PER_DOC], start=1):
        rows = [
            [_docx_text(cell) for cell in row.findall("./w:tc", _WORD)]
            for row in table.findall("./w:tr", _WORD)
        ]
        rows = [row for row in rows if row]
        if not rows:
            continue
        width = max(len(row) for row in rows)
        headers = [value.strip() or f"column_{position}" for position, value in enumerate(rows[0], start=1)]
        headers.extend(f"column_{position}" for position in range(len(headers) + 1, width + 1))
        tables.append(
            DocumentTableSchema(
                table_id=f"T{index}",
                page_number=1,
                columns=headers,
                rows=[row + [""] * (width - len(row)) for row in rows[1:21]],
                extraction_method="docx_xml",
                verified=True,
                warnings=["DOCX does not retain stable rendered page boundaries."],
            )
        )

    if not text:
        warnings.append("docx_contains_no_extractable_text_may_require_ocr")
        readiness_status = "ocr_required"
        extraction_status = "image_only_or_empty"
    else:
        readiness_status = "ready"
        extraction_status = "text_based"
    pages = [
        DocumentPageSchema(
            page_number=1,
            char_count=len(text),
            extracted_text=text,
            extraction_method="docx_xml",
            is_likely_scanned=not bool(text),
            has_table_like_text=bool(tables),
            warnings=list(warnings),
        )
    ]
    return pages, tables, extraction_status, readiness_status, warnings


def scan_prompt_injections(text: str) -> list[str]:
    warnings: list[str] = []
    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(text):
            warnings.append("prompt_injection_pattern_detected")
            break
    return warnings


def _extract_pdf_pages(raw_bytes: bytes) -> tuple[list[DocumentPageSchema], str, str, list[str]]:
    """Parse PDF pages with strict bounds and scanned-page detection."""
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover
        raise DocumentValidationError("PDF parser (pypdf) is unavailable.") from exc

    warnings: list[str] = []
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except PdfReadError as exc:
        raise DocumentValidationError(f"Could not read PDF: {exc}") from exc

    if reader.is_encrypted:
        return [], "unsupported_or_encrypted", "rejected", ["Encrypted PDFs are not supported."]

    total_pages = len(reader.pages)
    if total_pages == 0:
        return [], "unsupported_or_encrypted", "rejected", ["PDF contains zero pages."]
    if total_pages > MAX_PDF_PAGES:
        warnings.append(f"PDF has {total_pages} pages; truncated to first {MAX_PDF_PAGES} pages.")

    pages: list[DocumentPageSchema] = []
    remaining_chars = MAX_EXTRACTED_CHARS
    scanned_count = 0

    for idx, page in enumerate(reader.pages[:MAX_PDF_PAGES], start=1):
        page_warnings: list[str] = []
        try:
            raw_text = page.extract_text() or ""
        except Exception:
            raw_text = ""
            page_warnings.append("page_extraction_error")

        cleaned = re.sub(r"\n{3,}", "\n\n", raw_text)
        cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
        if len(cleaned) > remaining_chars:
            cleaned = cleaned[:remaining_chars]
            page_warnings.append("page_text_truncated_by_budget")
        remaining_chars = max(0, remaining_chars - len(cleaned))

        alnum_chars = sum(1 for ch in cleaned if ch.isalnum())
        likely_scanned = alnum_chars < 25
        if likely_scanned:
            scanned_count += 1
            page_warnings.append("insufficient_extractable_text_may_require_ocr")

        has_table_like = bool(
            re.search(r"\|.+\|", cleaned)
            or re.search(r"\S+\s{2,}\S+\s{2,}\S+", cleaned)
        )
        pages.append(
            DocumentPageSchema(
                page_number=idx,
                char_count=len(cleaned),
                extracted_text=cleaned,
                extraction_method="pypdf_text",
                is_likely_scanned=likely_scanned,
                has_table_like_text=has_table_like,
                warnings=page_warnings,
            )
        )
        if remaining_chars == 0:
            warnings.append("document_text_budget_reached")
            break

    if scanned_count == len(pages):
        extraction_status = "scanned_ocr_required"
        readiness_status = "ocr_required"
        warnings.append(
            "OCR required: this PDF contains insufficient extractable text and may consist of scanned images or charts."
        )
    elif scanned_count > 0:
        extraction_status = "mixed_text_and_scanned"
        readiness_status = "partial_warnings"
        warnings.append(
            f"{scanned_count} of {len(pages)} pages have minimal extractable text and may contain scanned images or charts."
        )
    else:
        extraction_status = "text_based"
        readiness_status = "ready"

    return pages, extraction_status, readiness_status, warnings


def _extract_structured_file(
    file_type: str, raw_bytes: bytes
) -> tuple[list[DocumentPageSchema], list[DocumentTableSchema], str, str, list[str]]:
    """Extract bounded text and structured table preview for CSV, Parquet, JSON, and plain text."""
    warnings: list[str] = []
    tables: list[DocumentTableSchema] = []
    if file_type in {"csv", "parquet"}:
        suffix = f".{file_type}"
        with tempfile.TemporaryDirectory(prefix="mt-doc-") as tmp_dir:
            tmp_path = Path(tmp_dir) / f"input{suffix}"
            tmp_path.write_bytes(raw_bytes)
            con = duckdb.connect(":memory:")
            try:
                reader_fn = "read_csv_auto" if file_type == "csv" else "read_parquet"
                rel = con.execute(f"SELECT * FROM {reader_fn}(?) LIMIT 20", [str(tmp_path)])
                columns = [desc[0] for desc in rel.description]
                preview_rows = [[str(cell) if cell is not None else "" for cell in row] for row in rel.fetchall()]
                count_row = con.execute(f"SELECT COUNT(*) FROM {reader_fn}(?)", [str(tmp_path)]).fetchone()
                total_rows = int(count_row[0]) if count_row else len(preview_rows)
            finally:
                con.close()

        tables.append(
            DocumentTableSchema(
                table_id="T1",
                page_number=1,
                columns=columns,
                rows=preview_rows,
                extraction_method="duckdb_structured",
                verified=True,
                warnings=[],
            )
        )
        summary_text = (
            f"Structured {file_type.upper()} dataset with {total_rows} rows and {len(columns)} columns: "
            f"{', '.join(columns[:20])}."
        )
        pages = [
            DocumentPageSchema(
                page_number=1,
                char_count=len(summary_text),
                extracted_text=summary_text,
                extraction_method="duckdb_structured",
                is_likely_scanned=False,
                has_table_like_text=True,
            )
        ]
        return pages, tables, "structured_data", "ready", warnings

    text = raw_bytes.decode("utf-8")[:MAX_EXTRACTED_CHARS]
    if len(raw_bytes) > MAX_EXTRACTED_CHARS:
        warnings.append("document_text_budget_reached")
    pages = [
        DocumentPageSchema(
            page_number=1,
            char_count=len(text),
            extracted_text=text,
            extraction_method="structured_parser" if file_type == "json" else "plain_text",
            is_likely_scanned=False,
            has_table_like_text=file_type == "json",
        )
    ]
    return pages, tables, "text_based" if file_type == "text" else "structured_data", "ready", warnings


def _detect_sections_and_tables(
    pages: list[DocumentPageSchema], existing_tables: list[DocumentTableSchema]
) -> tuple[list[DocumentSectionSchema], list[DocumentTableSchema]]:
    sections: list[DocumentSectionSchema] = []
    tables: list[DocumentTableSchema] = list(existing_tables)
    sec_idx = 0
    tbl_idx = len(tables)

    for page in pages:
        lines = [line.strip() for line in page.extracted_text.splitlines() if line.strip()]
        current_title = f"Page {page.page_number}"
        current_lines: list[str] = []

        for line in lines:
            is_heading = (
                len(line) <= 80
                and (
                    re.match(r"^(?:#{1,3}\s+|\d+(?:\.\d+)?[.)]\s+)[A-Za-z]", line)
                    or (line.isupper() and len(line.split()) <= 8)
                )
            )
            if is_heading:
                if current_lines:
                    sec_idx += 1
                    sections.append(
                        DocumentSectionSchema(
                            section_id=f"sec-{sec_idx}",
                            title=current_title,
                            page_number=page.page_number,
                            text="\n".join(current_lines)[:2000],
                        )
                    )
                    current_lines = []
                current_title = line.lstrip("# ").strip()
            else:
                current_lines.append(line)

        if current_lines:
            sec_idx += 1
            sections.append(
                DocumentSectionSchema(
                    section_id=f"sec-{sec_idx}",
                    title=current_title,
                    page_number=page.page_number,
                    text="\n".join(current_lines)[:2000],
                )
            )

        # Heuristic pipe-table detection for text pages
        if not existing_tables and tbl_idx < MAX_TABLES_PER_DOC:
            pipe_lines = [line for line in lines if line.count("|") >= 2]
            if len(pipe_lines) >= 2:
                parsed_rows = [
                    [cell.strip() for cell in row.strip("|").split("|")]
                    for row in pipe_lines[:21]
                    if not re.match(r"^[\s|\-:]+$", row)
                ]
                if len(parsed_rows) >= 2:
                    tbl_idx += 1
                    tables.append(
                        DocumentTableSchema(
                            table_id=f"T{tbl_idx}",
                            page_number=page.page_number,
                            columns=parsed_rows[0],
                            rows=parsed_rows[1:],
                            extraction_method="heuristic_text_table",
                            verified=False,
                            warnings=["Heuristic PDF text-table extraction; verify against source data."],
                        )
                    )

    return sections, tables


def _classify_document(filename: str, file_type: str, full_text: str) -> str:
    if file_type in {"csv", "parquet"}:
        return "dataset_file"
    if file_type == "sql":
        return "kpi_definition"
    lower = f"{filename} {filename} {full_text[:4000]}".lower()
    categories: list[tuple[str, tuple[str, ...]]] = [
        ("financial_report", ("financial", "revenue", "ebitda", "margin", "profit", "q1", "q2", "q3", "q4", "fiscal")),
        ("settlement_statement", ("settlement", "payout", "reconcil", "ledger", "unmatched")),
        ("incident_report", ("incident", "outage", "postmortem", "root cause", "sev1", "sev2")),
        ("data_quality_report", ("data quality", "null rate", "duplicate", "schema drift", "contract")),
        ("kpi_definition", ("kpi definition", "metric definition", "sql definition", "formula")),
        ("requirements", ("requirement", "specification", "acceptance criteria")),
    ]
    best_kind = "general_business"
    best_score = 0
    for kind, keywords in categories:
        score = sum(lower.count(k) for k in keywords)
        if score > best_score:
            best_score = score
            best_kind = kind
    return best_kind


def _extract_sql_definitions(full_text: str) -> dict[str, str]:
    """Deterministically extract labeled SELECT/WITH SQL blocks from document text."""
    definitions: dict[str, str] = {}
    sql_matches = list(
        re.finditer(
            r"(?is)(?:^|\n)(?P<label>[^\n]{0,80}?)\n\s*(?P<sql>(?:WITH|SELECT)\b[\s\S]{10,1200}?;)",
            full_text,
        )
    )
    for idx, match in enumerate(sql_matches[:6], start=1):
        raw_label = " ".join((match.group("label") or "").split())
        sql_text = " ".join(match.group("sql").split())
        label_lower = raw_label.lower()
        if "v1" in label_lower or "old" in label_lower or "baseline" in label_lower or "original" in label_lower:
            key = "v1"
        elif "v2" in label_lower or "new" in label_lower or "candidate" in label_lower and "join" not in label_lower:
            key = "v2"
        elif "join" in label_lower:
            key = "candidate_join"
        else:
            key = f"sql_{idx}"
        if key not in definitions:
            definitions[key] = sql_text
    return definitions


def _extract_deterministic_context(
    document_id: str,
    content_hash: str,
    filename: str,
    document_kind: str,
    pages: list[DocumentPageSchema],
    sections: list[DocumentSectionSchema],
    tables: list[DocumentTableSchema],
    readiness_status: str,
    has_connection: bool,
    has_datasets: bool,
    user_question: str | None = None,
) -> BusinessContextSchema:
    full_text = "\n\n".join(p.extracted_text for p in pages)
    lower = full_text.lower()

    metrics_found = [m for m in _METRIC_KEYWORDS if m in lower]
    periods_found = sorted(set(_PERIOD_REGEX.findall(full_text)))[:12]

    currencies: list[str] = []
    for sym, label in [("$", "USD ($)"), ("USD", "USD"), ("₹", "INR (₹)"), ("INR", "INR"), ("€", "EUR (€)"), ("%", "Percentage (%)")]:
        if sym in full_text and label not in currencies:
            currencies.append(label)

    claims: list[ReportedClaimSchema] = []
    numerical_evidence: list[dict[str, str | int | None]] = []
    citations: list[SourceCitationSchema] = []

    sec_by_page: dict[int, list[DocumentSectionSchema]] = {}
    for sec in sections:
        sec_by_page.setdefault(sec.page_number, []).append(sec)

    claim_counter = 0
    for page in pages:
        page_secs = sec_by_page.get(page.page_number, [])
        default_sec = page_secs[0].section_id if page_secs else None
        for match in _CLAIM_REGEX.finditer(page.extracted_text):
            sentence = " ".join(match.group("sentence").split())
            if len(sentence) < 15 or len(sentence) > 360:
                continue
            num_match = _PERCENT_OR_CURRENCY.search(sentence)
            if not num_match:
                continue
            claim_counter += 1
            if claim_counter > MAX_CLAIMS_PER_DOC:
                break
            val = num_match.group("val").strip()
            unit = "%" if "%" in val else ("currency" if any(c in val for c in "$₹€£") else None)
            s_lower = sentence.lower()
            direction: str = "unknown"
            if any(w in s_lower for w in ("declined", "dropped", "decreased", "down", "fell", "loss")):
                direction = "decrease"
            elif any(w in s_lower for w in ("increased", "grew", "rose", "up", "gain", "higher")):
                direction = "increase"
            metric_name = next((m for m in metrics_found if m in s_lower), None)
            citation = SourceCitationSchema(
                document_id=document_id,
                content_hash=content_hash,
                page_number=page.page_number,
                section_id=default_sec,
                excerpt=sentence[:240],
                extraction_method=page.extraction_method,
            )
            citations.append(citation)
            claims.append(
                ReportedClaimSchema(
                    claim_id=f"claim-{claim_counter}",
                    claim_text=sentence,
                    metric_name=metric_name,
                    numerical_value=val,
                    unit=unit,
                    direction=direction,  # type: ignore[arg-type]
                    comparison_period=periods_found[0] if periods_found else None,
                    validation_status="unverified_document_claim",
                    evidence_type="reported_claim",
                    citation=citation,
                )
            )
            numerical_evidence.append(
                {
                    "claim_id": f"claim-{claim_counter}",
                    "value": val,
                    "unit": unit,
                    "metric": metric_name,
                    "page_number": page.page_number,
                    "section_id": default_sec,
                    "status": "unverified_document_claim",
                }
            )
        if claim_counter >= MAX_CLAIMS_PER_DOC:
            break

    # Primary & secondary questions
    primary_questions: list[str] = []
    if user_question and user_question.strip():
        primary_questions.append(user_question.strip())
    explicit_questions = [
        line.strip()
        for line in full_text.splitlines()
        if "?" in line and 15 <= len(line.strip()) <= 240
    ]
    for q in explicit_questions[:3]:
        if q not in primary_questions:
            primary_questions.append(q)
    if not primary_questions:
        if claims:
            primary_questions.append(
                f"Verify the {len(claims)} reported numerical claims in {filename} and explain any material variances."
            )
        else:
            primary_questions.append(f"Summarize key findings, risks, and missing data in {filename}.")

    objective = (
        user_question.strip()
        if user_question and user_question.strip()
        else (sections[0].title if sections else f"Investigate business claims in {filename}")
    )

    missing_inputs: list[str] = []
    if readiness_status == "ocr_required":
        missing_inputs.append("OCR text extraction (document has insufficient selectable text)")
    if not has_connection:
        missing_inputs.append("Authorized database connection for live SQL verification")
    if not has_datasets and document_kind != "dataset_file":
        missing_inputs.append("Supporting CSV/Parquet dataset or historical snapshot versions")

    ambiguities: list[str] = []
    if any(not t.verified for t in tables):
        ambiguities.append("Extracted PDF text tables are heuristic and require structured verification.")
    if not periods_found:
        ambiguities.append("No explicit comparison period detected in document text.")

    recommended_caps = ["document_intelligence"]
    if document_kind in {"financial_report", "kpi_definition"}:
        recommended_caps.extend(["sql_execution", "historical_replay", "dataset_diff", "sql_regression", "metric_contracts"])
    elif document_kind == "settlement_statement":
        recommended_caps.extend(["reconciliation", "join_audit", "dataset_diff", "sql_execution"])
    elif document_kind in {"data_quality_report", "incident_report"}:
        recommended_caps.extend(["incident_investigation", "metric_contracts", "join_audit"])
    elif document_kind == "dataset_file":
        recommended_caps.extend(["dataset_profiling", "sql_execution", "dataset_diff"])
    else:
        recommended_caps.append("sql_execution")

    if "settlement" in lower or "reconcil" in lower:
        for cap in ("reconciliation", "join_audit"):
            if cap not in recommended_caps:
                recommended_caps.append(cap)
    if "forecast" in lower or "weekly" in lower or "trend" in lower:
        recommended_caps.append("timeseries_analysis")

    extracted_defs = _extract_sql_definitions(full_text)

    return BusinessContextSchema(
        business_objective=objective[:400],
        primary_questions=primary_questions[:4],
        secondary_questions=explicit_questions[3:6],
        relevant_entities=[t.table_id for t in tables[:10]],
        relevant_metrics=metrics_found[:12],
        metric_definitions=extracted_defs,
        time_periods=periods_found[:6],
        comparison_periods=periods_found[1:4] if len(periods_found) > 1 else [],
        currency_and_units=currencies,
        business_constraints=[],
        reported_claims=claims,
        extracted_numerical_evidence=numerical_evidence,
        requested_deliverables=["Verified executive findings", "Evidence-cited report"],
        relevant_datasets=[filename] if document_kind == "dataset_file" else [],
        potentially_relevant_capabilities=list(dict.fromkeys(recommended_caps)),
        missing_inputs=missing_inputs,
        ambiguities=ambiguities,
        source_citations=citations[:20],
    )


def analyze_document_content(
    *,
    document_id: str,
    filename: str,
    raw_bytes: bytes,
    user_question: str | None = None,
    has_connection: bool = False,
    has_datasets: bool = False,
) -> DocumentAnalysisResult:
    """Run the deterministic document pipeline without database access.

    This is deliberately shared by the main API and the isolated document
    worker so parsing, claim extraction, and evidence recommendations cannot
    drift between execution modes.
    """
    safe_name = sanitize_filename(filename)
    file_type = detect_file_type(safe_name)
    validate_magic_bytes(file_type, raw_bytes)
    content_hash = hashlib.sha256(raw_bytes).hexdigest()

    if file_type == "pdf":
        pages, extraction_status, readiness_status, parse_warnings = _extract_pdf_pages(raw_bytes)
        existing_tables: list[DocumentTableSchema] = []
    elif file_type == "docx":
        pages, existing_tables, extraction_status, readiness_status, parse_warnings = _extract_docx(raw_bytes)
    else:
        pages, existing_tables, extraction_status, readiness_status, parse_warnings = _extract_structured_file(
            file_type, raw_bytes
        )

    sections, tables = _detect_sections_and_tables(pages, existing_tables)
    combined_text = "\n".join(page.extracted_text for page in pages)
    warnings = list(dict.fromkeys([*parse_warnings, *scan_prompt_injections(combined_text)]))
    document_kind = _classify_document(safe_name, file_type, combined_text)
    business_context = _extract_deterministic_context(
        document_id=document_id,
        content_hash=content_hash,
        filename=safe_name,
        document_kind=document_kind,
        pages=pages,
        sections=sections,
        tables=tables,
        readiness_status=readiness_status,
        has_connection=has_connection,
        has_datasets=has_datasets,
        user_question=user_question,
    )
    return DocumentAnalysisResult(
        filename=safe_name,
        file_type=file_type,
        content_hash=content_hash,
        pages=pages,
        sections=sections,
        tables=tables,
        document_kind=document_kind,
        extraction_status=extraction_status,
        readiness_status=readiness_status,
        warnings=warnings,
        business_context=business_context,
    )


class DocumentIntelligenceService:
    """Workspace-scoped structured document ingestion and retrieval."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _analyze_document(
        self,
        *,
        document_id: str,
        filename: str,
        raw_bytes: bytes,
        user_question: str | None,
        has_connection: bool,
        has_datasets: bool,
        local_only: bool = False,
    ) -> DocumentAnalysisResult:
        """Prefer the configured private worker, with a bounded local fallback."""
        from app.config import get_settings
        from app.services.worker_client import DocumentWorkerClient, WorkerUnavailableError

        settings = get_settings()
        if settings.rag_worker_url and not local_only:
            try:
                return await DocumentWorkerClient(settings.rag_worker_url).analyze(
                    document_id=document_id,
                    filename=filename,
                    raw_bytes=raw_bytes,
                    user_question=user_question,
                    has_connection=has_connection,
                    has_datasets=has_datasets,
                )
            except WorkerUnavailableError as exc:
                # Preserve document availability while making a failed optional
                # worker observable in structured service logs.
                logger.warning("document_worker_fallback", error=safe_error(exc))

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(
                    analyze_document_content,
                    document_id=document_id,
                    filename=filename,
                    raw_bytes=raw_bytes,
                    user_question=user_question,
                    has_connection=has_connection,
                    has_datasets=has_datasets,
                ),
                timeout=PARSING_TIMEOUT_SECONDS,
            )
        except TimeoutError as exc:
            raise DocumentValidationError("Document parsing exceeded the time budget.") from exc

    async def ingest(
        self,
        *,
        user: User,
        workspace_id: UUID,
        filename: str,
        mime_type: str,
        raw_bytes: bytes,
        user_question: str | None = None,
        has_connection: bool = False,
        has_datasets: bool = False,
        local_only: bool = False,
    ) -> tuple[Document, DocumentDetailRead]:
        doc_id = uuid4()
        analysis = await self._analyze_document(
            document_id=str(doc_id),
            filename=filename,
            raw_bytes=raw_bytes,
            user_question=user_question,
            has_connection=has_connection,
            has_datasets=has_datasets,
            local_only=local_only,
        )
        safe_name = analysis.filename
        file_type = analysis.file_type
        content_hash = analysis.content_hash
        pages = analysis.pages
        sections = analysis.sections
        tables = analysis.tables
        doc_kind = analysis.document_kind
        extraction_status = analysis.extraction_status
        readiness_status = analysis.readiness_status
        all_warnings = analysis.warnings
        business_ctx = analysis.business_context

        doc = Document(
            id=doc_id,
            workspace_id=workspace_id,
            user_id=user.id,
            filename=safe_name,
            file_type=file_type,
            mime_type=mime_type or "application/octet-stream",
            byte_size=len(raw_bytes),
            content_hash=content_hash,
            page_count=max(1, len(pages)),
            document_kind=doc_kind,
            extraction_status=extraction_status,
            readiness_status=readiness_status,
            warnings_json=all_warnings,
            business_context_json=business_ctx.model_dump(),
            sections_json=[s.model_dump() for s in sections],
            tables_json=[t.model_dump() for t in tables],
            recommended_capabilities=business_ctx.potentially_relevant_capabilities,
        )
        self.db.add(doc)
        await self.db.flush()

        for page in pages:
            self.db.add(
                DocumentPage(
                    document_id=doc.id,
                    page_number=page.page_number,
                    char_count=page.char_count,
                    extracted_text=page.extracted_text,
                    extraction_method=page.extraction_method,
                    is_likely_scanned=page.is_likely_scanned,
                    has_table_like_text=page.has_table_like_text,
                    warnings_json=page.warnings,
                )
            )

        evidence_reads: list[DocumentEvidenceRead] = []
        for claim in business_ctx.reported_claims:
            ev_id = uuid4()
            self.db.add(
                DocumentEvidence(
                    id=ev_id,
                    document_id=doc.id,
                    workspace_id=workspace_id,
                    content_hash=content_hash,
                    page_number=claim.citation.page_number,
                    section_id=claim.citation.section_id,
                    evidence_type=claim.evidence_type,
                    extraction_method=claim.citation.extraction_method,
                    extracted_text=claim.claim_text,
                    numerical_value=claim.numerical_value,
                    unit=claim.unit,
                    validation_status=claim.validation_status,
                    warnings_json=[],
                    metadata_json={"claim_id": claim.claim_id, "metric_name": claim.metric_name},
                )
            )
            evidence_reads.append(
                DocumentEvidenceRead(
                    id=str(ev_id),
                    document_id=str(doc.id),
                    content_hash=content_hash,
                    page_number=claim.citation.page_number,
                    section_id=claim.citation.section_id,
                    evidence_type=claim.evidence_type,
                    extraction_method=claim.citation.extraction_method,
                    extracted_text=claim.claim_text,
                    numerical_value=claim.numerical_value,
                    unit=claim.unit,
                    validation_status=claim.validation_status,
                    warnings=[],
                )
            )

        await self.db.flush()
        detail = DocumentDetailRead(
            id=str(doc.id),
            workspace_id=str(doc.workspace_id),
            filename=doc.filename,
            file_type=doc.file_type,
            mime_type=doc.mime_type,
            byte_size=doc.byte_size,
            content_hash=doc.content_hash,
            page_count=doc.page_count,
            document_kind=doc.document_kind,
            extraction_status=doc.extraction_status,
            readiness_status=doc.readiness_status,
            warnings=list(doc.warnings_json),
            recommended_capabilities=list(doc.recommended_capabilities),
            business_context=business_ctx,
            created_at=doc.created_at.isoformat(),
            pages=pages,
            sections=sections,
            tables=tables,
            evidence=evidence_reads,
        )
        return doc, detail

    async def list_for_workspace(self, workspace_id: UUID) -> list[DocumentSummaryRead]:
        docs = list(
            (
                await self.db.execute(
                    select(Document)
                    .where(Document.workspace_id == workspace_id)
                    .order_by(Document.created_at.desc())
                    .limit(100)
                )
            ).scalars()
        )
        return [
            DocumentSummaryRead(
                id=str(d.id),
                workspace_id=str(d.workspace_id),
                filename=d.filename,
                file_type=d.file_type,
                mime_type=d.mime_type,
                byte_size=d.byte_size,
                content_hash=d.content_hash,
                page_count=d.page_count,
                document_kind=d.document_kind,
                extraction_status=d.extraction_status,
                readiness_status=d.readiness_status,
                warnings=list(d.warnings_json),
                recommended_capabilities=list(d.recommended_capabilities),
                business_context=BusinessContextSchema.model_validate(d.business_context_json),
                created_at=d.created_at.isoformat(),
            )
            for d in docs
        ]

    async def get_detail(self, workspace_id: UUID, document_id: UUID) -> DocumentDetailRead | None:
        doc = (
            await self.db.execute(
                select(Document).where(Document.id == document_id, Document.workspace_id == workspace_id)
            )
        ).scalars().first()
        if doc is None:
            return None
        pages = list(
            (
                await self.db.execute(
                    select(DocumentPage)
                    .where(DocumentPage.document_id == doc.id)
                    .order_by(DocumentPage.page_number.asc())
                )
            ).scalars()
        )
        evidence = list(
            (
                await self.db.execute(
                    select(DocumentEvidence)
                    .where(DocumentEvidence.document_id == doc.id)
                    .order_by(DocumentEvidence.page_number.asc())
                )
            ).scalars()
        )
        return DocumentDetailRead(
            id=str(doc.id),
            workspace_id=str(doc.workspace_id),
            filename=doc.filename,
            file_type=doc.file_type,
            mime_type=doc.mime_type,
            byte_size=doc.byte_size,
            content_hash=doc.content_hash,
            page_count=doc.page_count,
            document_kind=doc.document_kind,
            extraction_status=doc.extraction_status,
            readiness_status=doc.readiness_status,
            warnings=list(doc.warnings_json),
            recommended_capabilities=list(doc.recommended_capabilities),
            business_context=BusinessContextSchema.model_validate(doc.business_context_json),
            created_at=doc.created_at.isoformat(),
            pages=[
                DocumentPageSchema(
                    page_number=p.page_number,
                    char_count=p.char_count,
                    extracted_text=p.extracted_text,
                    extraction_method=p.extraction_method,
                    is_likely_scanned=p.is_likely_scanned,
                    has_table_like_text=p.has_table_like_text,
                    warnings=list(p.warnings_json),
                )
                for p in pages
            ],
            sections=[DocumentSectionSchema.model_validate(s) for s in doc.sections_json],
            tables=[DocumentTableSchema.model_validate(t) for t in doc.tables_json],
            evidence=[
                DocumentEvidenceRead(
                    id=str(ev.id),
                    document_id=str(ev.document_id),
                    content_hash=ev.content_hash,
                    page_number=ev.page_number,
                    section_id=ev.section_id,
                    evidence_type=ev.evidence_type,
                    extraction_method=ev.extraction_method,
                    extracted_text=ev.extracted_text,
                    numerical_value=ev.numerical_value,
                    unit=ev.unit,
                    validation_status=ev.validation_status,
                    warnings=list(ev.warnings_json),
                )
                for ev in evidence
            ],
        )

    async def delete_document(self, workspace_id: UUID, document_id: UUID) -> bool:
        doc = (
            await self.db.execute(
                select(Document).where(Document.id == document_id, Document.workspace_id == workspace_id)
            )
        ).scalars().first()
        if doc is None:
            return False
        await self.db.delete(doc)
        await self.db.flush()
        return True
