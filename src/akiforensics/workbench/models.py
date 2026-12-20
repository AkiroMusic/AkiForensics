"""Typed contracts for the local investigation workbench.

All models are strict (extra fields rejected) and JSON-safe: no runtime
signal arrays, filesystem paths for artifacts, or API secrets ever appear
in a persisted snapshot. Numeric observations must be finite; "unreadable"
and "absence reported" are distinct outcomes, never a zero or a guess.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import (BaseModel, ConfigDict, Field, SecretStr,
                      model_validator)

FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]

CaseMode = Literal["investigation", "independent_review"]
CaseStatus = Literal["imported", "analyzing", "ready", "reviewing",
                     "complete", "failed"]
JobState = Literal["queued", "running", "succeeded", "failed",
                   "interrupted", "cancelled"]
JobKind = Literal["analysis", "extraction", "interpretation", "export"]
ReviewState = Literal["offered", "preparing", "awaiting_material",
                      "extracting", "needs_confirmation", "submitted",
                      "skipped", "inconclusive"]
TerminalReviewStates = frozenset({"submitted", "skipped", "inconclusive"})
AssessmentStatus = Literal["unreviewed", "consistent", "conflicting",
                           "insufficient"]
ReadingMethod = Literal["software_export", "screen_display",
                        "graph_estimate", "user_note"]
ObservationOutcome = Literal["value", "absence_reported", "unreadable"]
ArtifactKind = Literal["audio_source", "screenshot", "measurement_json",
                       "plot", "transmitted_image", "export_html",
                       "export_json", "export_manifest", "export_bundle"]
ReviewAction = Literal["prepared", "skip", "resume", "mark_inconclusive"]
ChannelSelector = Literal["mono", "left", "right"]


class WB(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> datetime:
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc)


class ArtifactRegion(WB):
    x: FiniteFloat = Field(ge=0.0, le=1.0)
    y: FiniteFloat = Field(ge=0.0, le=1.0)
    width: FiniteFloat = Field(gt=0.0, le=1.0)
    height: FiniteFloat = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _inside_image(self):
        if self.x + self.width > 1.0 + 1e-9 or self.y + self.height > 1.0 + 1e-9:
            raise ValueError("region must lie inside the image")
        return self


class SourceAsset(WB):
    id: uuid.UUID
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(ge=1)
    display_name: str = Field(min_length=1, max_length=255)
    artifact_id: uuid.UUID
    format: str
    sample_rate: int = Field(gt=0)
    channels: int = Field(ge=1, le=2)
    channel_layout: str
    duration_s: FiniteFloat = Field(gt=0)


class ArtifactRef(WB):
    id: uuid.UUID
    case_id: uuid.UUID
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: str
    bytes: int = Field(ge=1)
    kind: ArtifactKind
    parent_artifact_id: uuid.UUID | None = None


class MutationContext(WB):
    expected_revision: int = Field(ge=0)
    request_id: uuid.UUID


class MeasurementScope(WB):
    source_asset_id: uuid.UUID
    start_sample: int = Field(ge=0)
    end_sample: int = Field(gt=0)
    sample_rate: int = Field(gt=0)
    channel_selector: ChannelSelector = "mono"
    algorithm: str
    version: str
    fft_size: int | None = None
    window: str | None = None

    @model_validator(mode="after")
    def _ordered(self):
        if self.end_sample <= self.start_sample:
            raise ValueError("end_sample must exceed start_sample")
        return self


class AnalysisSettings(WB):
    thresholds: dict = Field(default_factory=dict)
    thresholds_version: str
    software_version: str
    limits: dict = Field(default_factory=dict)

    def canonical_sha256(self) -> str:
        blob = json.dumps(self.model_dump(mode="json"), sort_keys=True,
                          ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class AnalysisRun(WB):
    run_id: uuid.UUID
    job_id: uuid.UUID
    source_id: uuid.UUID
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    versions: dict
    metrics: dict = Field(default_factory=dict)
    legacy_assessment: dict = Field(default_factory=dict)
    plot_artifact_ids: list[uuid.UUID] = Field(default_factory=list)
    candidate_scopes: list[MeasurementScope] = Field(default_factory=list)


class TaskSpec(WB):
    """Immutable review specification. Progress lives on ReviewTask, never
    here, so the fingerprint survives UI state changes."""

    kind: Literal["rx_spectral"]
    source_asset_id: uuid.UUID
    interval_start_s: FiniteFloat = Field(ge=0.0)
    interval_end_s: FiniteFloat = Field(gt=0.0)
    settings: dict = Field(default_factory=dict)
    finding_id: str
    mode: CaseMode

    @model_validator(mode="after")
    def _ordered(self):
        if self.interval_end_s <= self.interval_start_s:
            raise ValueError("interval_end_s must exceed interval_start_s")
        return self

    def fingerprint(self) -> str:
        blob = json.dumps(self.model_dump(mode="json"), sort_keys=True,
                          ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ReviewTask(WB):
    task_id: uuid.UUID
    case_id: uuid.UUID
    round: int = Field(ge=1)
    state: ReviewState
    spec: TaskSpec
    step: int = Field(ge=0, le=2)
    spec_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    blocker: str | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _hash_matches(self):
        if self.spec_sha256 != self.spec.fingerprint():
            raise ValueError("spec_sha256 does not match spec content")
        return self


class Observation(WB):
    observation_id: str = Field(min_length=1, max_length=80)
    feature: str = Field(min_length=1, max_length=80)
    outcome: ObservationOutcome
    value: FiniteFloat | None = None
    unit: str | None = None
    reading_method: ReadingMethod
    source_artifact_id: uuid.UUID | None = None
    region: ArtifactRegion | None = None
    channel: ChannelSelector | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _value_is_traceable(self):
        if self.outcome == "value":
            if self.value is None or self.unit is None:
                raise ValueError("value outcome requires a finite value and unit")
            if self.source_artifact_id is None or self.region is None:
                raise ValueError("value outcome requires a source artifact and region")
        elif self.value is not None:
            raise ValueError("non-value outcomes must not carry a numeric value")
        return self


class ObservationDraft(WB):
    draft_id: uuid.UUID
    task_id: uuid.UUID
    case_revision: int = Field(ge=0)
    artifact_ids: list[uuid.UUID]
    observations: list[Observation] = Field(default_factory=list)
    settings: dict = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    model_trace: dict = Field(default_factory=dict)
    created_at: datetime


class ConfirmDraft(WB):
    context: MutationContext
    draft_id: uuid.UUID
    accepted_observation_ids: list[str]
    unknown_observation_ids: list[str] = Field(default_factory=list)
    corrections: dict = Field(default_factory=dict)
    deviations: str = ""

    @model_validator(mode="after")
    def _no_duplicate_decisions(self):
        both = set(self.accepted_observation_ids) & set(self.unknown_observation_ids)
        if both:
            raise ValueError(f"observations marked both accepted and unknown: {sorted(both)}")
        return self


class EvidenceRecord(WB):
    evidence_id: uuid.UUID
    case_id: uuid.UUID
    task_id: uuid.UUID
    draft_id: uuid.UUID
    observations: list[Observation]
    deviations: str = ""
    supersedes: uuid.UUID | None = None
    created_at: datetime


class ScopedMeasurement(WB):
    feature: str
    scope: MeasurementScope
    value: FiniteFloat | None = None
    unit: str | None = None
    unknown_reason: str | None = None
    method: str
    version: str

    @model_validator(mode="after")
    def _value_or_reason(self):
        if (self.value is None) == (self.unknown_reason is None):
            raise ValueError("provide exactly one of value or unknown_reason")
        return self


class ConfirmedObservation(WB):
    evidence_id: uuid.UUID
    observation: Observation


class ComparisonResult(WB):
    comparison_id: uuid.UUID
    engine: ScopedMeasurement
    human: ConfirmedObservation
    result: Literal["consistent", "conflicting", "not_comparable"]
    strength: Literal["indicative", "descriptive"]
    reason: str
    tolerance: FiniteFloat | None = None


class InvestigationAssessment(WB):
    version: int = Field(ge=1)
    status: AssessmentStatus
    explanation: str = ""
    cited_evidence_ids: list[uuid.UUID] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    next_action: str | None = None
    created_at: datetime


class CaseVersions(WB):
    software: str
    thresholds: str
    evidence_model: str
    workbench_schema: int
    review_protocol: int
    prompt_revision: str


class CaseSnapshot(WB):
    case_id: uuid.UUID
    revision: int = Field(ge=0)
    mode: CaseMode
    status: CaseStatus
    source: SourceAsset
    analysis: AnalysisRun | None = None
    tasks: list[ReviewTask] = Field(default_factory=list)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    comparisons: list[ComparisonResult] = Field(default_factory=list)
    assessment: InvestigationAssessment | None = None
    versions: CaseVersions
    active_task_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _active_task_is_current(self):
        if self.active_task_id is None:
            return self
        match = [t for t in self.tasks if t.task_id == self.active_task_id]
        if len(match) != 1:
            raise ValueError("active_task_id must reference exactly one task")
        if match[0].state in TerminalReviewStates:
            raise ValueError("active_task_id must reference a nonterminal task")
        return self


class CaseSummary(WB):
    case_id: uuid.UUID
    display_name: str
    mode: CaseMode
    head_revision: int = Field(ge=0)
    status: CaseStatus
    latest_job_state: JobState | None = None
    updated_at: datetime


class JobRef(WB):
    job_id: uuid.UUID
    state: JobState


class JobRecord(WB):
    job_id: uuid.UUID
    kind: JobKind
    case_id: uuid.UUID
    task_id: uuid.UUID | None = None
    state: JobState
    stage: str | None = None
    error: str | None = None
    result_revision: int | None = None


class AnalysisJobPayload(WB):
    kind: Literal["analysis"] = "analysis"
    source_id: uuid.UUID
    settings_sha256: str


class ExtractionJobPayload(WB):
    kind: Literal["extraction"] = "extraction"
    task_id: uuid.UUID
    artifact_ids: list[uuid.UUID]
    consent_id: uuid.UUID


class InterpretationJobPayload(WB):
    kind: Literal["interpretation"] = "interpretation"
    case_revision: int
    consent_id: uuid.UUID


class ExportJobPayload(WB):
    kind: Literal["export"] = "export"
    case_revision: int


JobPayload = Annotated[Union[AnalysisJobPayload, ExtractionJobPayload,
                             InterpretationJobPayload, ExportJobPayload],
                       Field(discriminator="kind")]


class OperatorTaskView(WB):
    """Sanitized projection handed to an operator: no engine measurements,
    no analyst hypothesis, no local filesystem details."""

    task_id: uuid.UUID
    kind: Literal["rx_spectral"]
    step: Literal["preparing", "awaiting_material", "needs_confirmation"]
    source_alias: str
    interval_start_s: FiniteFloat
    interval_end_s: FiniteFloat
    copyable_location: str | None = None
    settings: dict = Field(default_factory=dict)
    instructions_zh: list[str] = Field(default_factory=list)
    intake_accepts: list[str] = Field(default_factory=list)


class SendConsent(WB):
    consent_id: uuid.UUID
    case_id: uuid.UUID
    task_id: uuid.UUID
    case_revision: int = Field(ge=0)
    artifact_ids: list[uuid.UUID]
    artifact_hashes: list[str]
    purposes: list[Literal["extraction", "interpretation"]]
    provider_profile_id: uuid.UUID
    confirmed_at: datetime

    @model_validator(mode="after")
    def _consistent(self):
        if len(self.artifact_ids) != len(self.artifact_hashes):
            raise ValueError("artifact ids and hashes must pair")
        if not self.artifact_ids:
            raise ValueError("consent needs at least one artifact")
        if not self.purposes:
            raise ValueError("consent needs at least one purpose")
        return self


class ProviderProfile(WB):
    profile_id: uuid.UUID
    base_url: str
    model_id: str
    text_capability: Literal["unknown", "supported", "unsupported"] = "unknown"
    image_capability: Literal["unknown", "supported", "unsupported"] = "unknown"
    updated_at: datetime


class CapabilityResult(WB):
    state: Literal["ok", "error", "not_configured"]
    text_capability: Literal["unknown", "supported", "unsupported"] = "unknown"
    image_capability: Literal["unknown", "supported", "unsupported"] = "unknown"
    error: str | None = None


class ExtractionRequest(WB):
    case_id: uuid.UUID
    task_id: uuid.UUID
    case_revision: int
    artifact_ids: list[uuid.UUID]
    prompt_revision: str


class InterpretationRequest(WB):
    case_id: uuid.UUID
    case_revision: int
    evidence_ids: list[uuid.UUID]
    prompt_revision: str


class ExtractionEnvelope(WB):
    draft: ObservationDraft
    model_trace: dict = Field(default_factory=dict)


class InterpretationDraft(WB):
    explanation: str = ""
    cited_evidence_ids: list[uuid.UUID] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    next_action: str | None = None


class ExportRef(WB):
    export_id: uuid.UUID
    case_id: uuid.UUID
    case_revision: int = Field(ge=0)
    snapshot_sha256: str
    state: Literal["building", "published", "failed"]
    artifact_ids: list[uuid.UUID] = Field(default_factory=list)


class ReviewOffer(WB):
    kind: Literal["rx_spectral"]
    finding_id: str
    interval_start_s: FiniteFloat
    interval_end_s: FiniteFloat
    reason: str
    blocker: str | None = None


class WorkbenchSettings(WB):
    data_dir: Path
    host: str = "127.0.0.1"
    port: int = Field(default=0, ge=0, le=65535)
    max_audio_bytes: int = 512 * 1024 * 1024
    max_audio_seconds: FiniteFloat = 600.0
    max_image_bytes: int = 20 * 1024 * 1024
    max_image_pixels: int = 25_000_000
    session_token: SecretStr | None = None
