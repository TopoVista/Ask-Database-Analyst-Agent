"""Typed schemas for structured document intelligence and business context."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


EvidenceType = Literal[
    "direct_text",
    "table_cell",
    "reported_claim",
    "metric_definition",
    "llm_interpretation",
]

ValidationStatus = Literal[
    "unverified_document_claim",
    "verified",
    "contradicted",
    "uncertain",
]


class DocumentPageSchema(BaseModel):
    page_number: int = Field(ge=1)
    char_count: int = Field(ge=0)
    extracted_text: str
    extraction_method: str
    is_likely_scanned: bool = False
    has_table_like_text: bool = False
    warnings: list[str] = Field(default_factory=list)


class DocumentSectionSchema(BaseModel):
    section_id: str
    title: str
    page_number: int = Field(ge=1)
    text: str


class DocumentTableSchema(BaseModel):
    table_id: str
    page_number: int = Field(ge=1)
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    extraction_method: str
    verified: bool = False
    warnings: list[str] = Field(default_factory=list)


class SourceCitationSchema(BaseModel):
    document_id: str
    content_hash: str
    page_number: int = Field(ge=1)
    section_id: str | None = None
    excerpt: str
    extraction_method: str


class ReportedClaimSchema(BaseModel):
    claim_id: str
    claim_text: str
    metric_name: str | None = None
    numerical_value: str | None = None
    unit: str | None = None
    direction: Literal["increase", "decrease", "flat", "unknown"] = "unknown"
    comparison_period: str | None = None
    validation_status: ValidationStatus = "unverified_document_claim"
    evidence_type: EvidenceType = "reported_claim"
    citation: SourceCitationSchema


class BusinessContextSchema(BaseModel):
    business_objective: str = ""
    primary_questions: list[str] = Field(default_factory=list)
    secondary_questions: list[str] = Field(default_factory=list)
    relevant_entities: list[str] = Field(default_factory=list)
    relevant_metrics: list[str] = Field(default_factory=list)
    metric_definitions: dict[str, str] = Field(default_factory=dict)
    time_periods: list[str] = Field(default_factory=list)
    comparison_periods: list[str] = Field(default_factory=list)
    currency_and_units: list[str] = Field(default_factory=list)
    business_constraints: list[str] = Field(default_factory=list)
    reported_claims: list[ReportedClaimSchema] = Field(default_factory=list)
    extracted_numerical_evidence: list[dict[str, str | int | None]] = Field(default_factory=list)
    requested_deliverables: list[str] = Field(default_factory=list)
    relevant_datasets: list[str] = Field(default_factory=list)
    potentially_relevant_capabilities: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    source_citations: list[SourceCitationSchema] = Field(default_factory=list)


class DocumentEvidenceRead(BaseModel):
    id: str
    document_id: str
    content_hash: str
    page_number: int
    section_id: str | None = None
    evidence_type: str
    extraction_method: str
    extracted_text: str
    numerical_value: str | None = None
    unit: str | None = None
    validation_status: str
    warnings: list[str] = Field(default_factory=list)


class DocumentSummaryRead(BaseModel):
    id: str
    workspace_id: str
    filename: str
    file_type: str
    mime_type: str
    byte_size: int
    content_hash: str
    page_count: int
    document_kind: str
    extraction_status: str
    readiness_status: str
    warnings: list[str] = Field(default_factory=list)
    recommended_capabilities: list[str] = Field(default_factory=list)
    business_context: BusinessContextSchema
    created_at: str


class DocumentDetailRead(DocumentSummaryRead):
    pages: list[DocumentPageSchema] = Field(default_factory=list)
    sections: list[DocumentSectionSchema] = Field(default_factory=list)
    tables: list[DocumentTableSchema] = Field(default_factory=list)
    evidence: list[DocumentEvidenceRead] = Field(default_factory=list)


class DocumentAnalysisResult(BaseModel):
    """Deterministic extraction result exchanged with the private document worker."""

    filename: str
    file_type: str
    content_hash: str
    pages: list[DocumentPageSchema] = Field(default_factory=list)
    sections: list[DocumentSectionSchema] = Field(default_factory=list)
    tables: list[DocumentTableSchema] = Field(default_factory=list)
    document_kind: str
    extraction_status: str
    readiness_status: str
    warnings: list[str] = Field(default_factory=list)
    business_context: BusinessContextSchema


class CapabilityStatusSchema(BaseModel):
    capability_id: str
    title: str
    status: Literal["completed", "running", "available", "unavailable", "skipped", "failed"]
    reason: str = ""
    missing_prerequisites: list[str] = Field(default_factory=list)
    duration_ms: int | None = None
    summary: str | None = None

