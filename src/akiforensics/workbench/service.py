"""Application service: transactional case mutations over the store.

Every command loads the current head, builds the next immutable snapshot and
commits it with the caller's idempotency context. Reviews are one-at-a-time;
attaching material never creates an observation by itself; model output is a
draft until the operator confirms it.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from .artifacts import ArtifactStore
from .models import (CaseSnapshot, ComparisonResult, ConfirmDraft,
                     ConfirmedObservation, EvidenceRecord,
                     InvestigationAssessment, MeasurementScope,
                     MutationContext, Observation, OperatorTaskView,
                     ReviewAction, ReviewTask, ScopedMeasurement,
                     SendConsent, TaskSpec)
from .store import CaseStore, StaleRevision
from .workflow import (MAX_AUTO_REVIEWS, RX_INSTRUCTIONS, RX_SETTINGS,
                       build_spec, compare_scope, offer_next)


class WorkflowError(RuntimeError):
    def __init__(self, message: str, *, current_revision: int | None = None):
        super().__init__(message)
        self.current_revision = current_revision


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CaseService:
    def __init__(self, store: CaseStore, artifacts: ArtifactStore):
        self.store = store
        self.artifacts = artifacts

    # -- offers -----------------------------------------------------------
    def offer_next(self, snapshot: CaseSnapshot):
        return offer_next(snapshot)

    # -- review lifecycle -------------------------------------------------
    def create_review(self, case_id: uuid.UUID, context: MutationContext,
                      finding_id: str, kind: str = "rx_spectral",
                      allow_more: bool = False) -> CaseSnapshot:
        head = self.store.get(case_id)
        if kind not in ("rx_spectral",):
            raise WorkflowError(f"unsupported review kind {kind}")
        if head.active_task_id is not None:
            raise WorkflowError("another review task is already active")
        finished = [t for t in head.tasks if t.state in
                    ("submitted", "skipped", "inconclusive")]
        if len(finished) >= MAX_AUTO_REVIEWS and not allow_more:
            raise WorkflowError(
                "three review tasks already finished; confirm continue")
        try:
            spec = build_spec(head, finding_id)
        except ValueError as exc:
            raise WorkflowError(str(exc)) from exc
        task = ReviewTask(
            task_id=uuid.uuid4(), case_id=case_id, round=len(head.tasks) + 1,
            state="preparing", spec=spec, step=0,
            spec_sha256=spec.fingerprint(),
            created_at=_now(), updated_at=_now())
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1,
            "tasks": head.tasks + [task],
            "active_task_id": task.task_id,
            "status": "reviewing",
            "updated_at": _now()})
        return self._commit(head, next_snapshot, context, {
            "command": "create_review", "finding_id": finding_id,
            "kind": kind, "allow_more": allow_more})

    def advance_task(self, task_id: uuid.UUID, context: MutationContext,
                     action: ReviewAction) -> CaseSnapshot:
        head, task = self._task(task_id)
        state = task.state
        if action == "prepared":
            _require_state(state, ("preparing",), action)
            task = task.model_copy(update={"state": "awaiting_material",
                                           "step": 1, "updated_at": _now()})
            status = "reviewing"
        elif action == "skip":
            _require_state(state, ("preparing", "awaiting_material",
                                   "needs_confirmation"), action)
            task = task.model_copy(update={"state": "skipped",
                                           "updated_at": _now()})
            status = "ready"
        elif action == "resume":
            _require_state(state, ("skipped", "inconclusive"), action)
            if head.active_task_id is not None and head.active_task_id != task_id:
                raise WorkflowError("another review task is active")
            task = task.model_copy(update={"state": "awaiting_material",
                                           "step": max(task.step, 1),
                                           "updated_at": _now()})
            status = "reviewing"
        elif action == "mark_inconclusive":
            _require_state(state, ("preparing", "awaiting_material",
                                   "needs_confirmation"), action)
            task = task.model_copy(update={"state": "inconclusive",
                                           "updated_at": _now()})
            status = "ready"
        else:  # pragma: no cover
            raise WorkflowError(f"unsupported action {action}")

        tasks = [task if t.task_id == task_id else t for t in head.tasks]
        active = (task_id if task.state not in
                  ("submitted", "skipped", "inconclusive") else None)
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1, "tasks": tasks,
            "active_task_id": active, "status": status,
            "updated_at": _now()})
        return self._commit(head, next_snapshot, context,
                            {"command": "advance_task", "action": action,
                             "task_id": str(task_id)})

    def attach_material(self, task_id: uuid.UUID, context: MutationContext,
                        artifact_id: uuid.UUID) -> CaseSnapshot:
        head, task = self._task(task_id)
        ref = self.artifacts.ref(artifact_id)
        if ref.case_id != head.case_id:
            raise WorkflowError("artifact belongs to a different case")
        if task.state in ("submitted", "skipped", "inconclusive"):
            raise WorkflowError(f"task is {task.state}; resume it first")
        if ref.kind not in ("screenshot", "measurement_json"):
            raise WorkflowError("only screenshots or measurement files can "
                                "be attached to a review task")
        updated = task.model_copy(update={"state": "awaiting_material",
                                          "step": max(task.step, 1),
                                          "updated_at": _now()})
        tasks = [updated if t.task_id == task_id else t for t in head.tasks]
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1, "tasks": tasks,
            "updated_at": _now()})
        return self._commit(head, next_snapshot, context,
                            {"command": "attach_material",
                             "task_id": str(task_id),
                             "artifact_id": str(artifact_id)})

    # -- consent, extraction, confirmation -------------------------------
    def create_consent(self, task_id: uuid.UUID,
                       artifact_ids: list[uuid.UUID],
                       purposes: list[str]) -> SendConsent:
        head, _task = self._task(task_id)
        refs = [self.artifacts.ref(aid) for aid in artifact_ids]
        for ref in refs:
            if ref.case_id != head.case_id:
                raise WorkflowError("artifact belongs to a different case")
        clean_purposes = [p for p in purposes
                          if p in ("extraction", "interpretation")]
        if not clean_purposes:
            raise WorkflowError("consent needs a supported purpose")
        consent = SendConsent(
            consent_id=uuid.uuid4(), case_id=head.case_id, task_id=task_id,
            case_revision=head.revision,
            artifact_ids=[r.id for r in refs],
            artifact_hashes=[r.sha256 for r in refs],
            purposes=clean_purposes,
            provider_profile_id=uuid.uuid4(),
            confirmed_at=_now())
        self.store.save_consent(consent)
        return consent

    def request_extraction(self, task_id: uuid.UUID,
                           context: MutationContext, consent_id: uuid.UUID,
                           gateway) -> CaseSnapshot:
        from .ai import PROMPT_REVISION
        from .models import ExtractionRequest
        head, task = self._task(task_id)
        if task.state not in ("preparing", "awaiting_material"):
            raise WorkflowError(f"task is {task.state}; cannot extract")
        consent = self.store.get_consent(consent_id)
        if consent.task_id != task_id:
            raise WorkflowError("consent belongs to a different task")
        if consent.case_revision != head.revision:
            raise WorkflowError("consent is stale; re-approve the material")
        view = self.operator_view(task_id)
        request = ExtractionRequest(
            case_id=head.case_id, task_id=task_id,
            case_revision=head.revision, artifact_ids=consent.artifact_ids,
            prompt_revision=PROMPT_REVISION)
        envelope = gateway.extract(
            request, consent, operator_view=view.model_dump(mode="json"),
            task_interval_s=(task.spec.interval_start_s,
                             task.spec.interval_end_s),
            mode=head.mode)
        updated = task.model_copy(update={"state": "needs_confirmation",
                                          "step": 2, "updated_at": _now()})
        tasks = [updated if t.task_id == task_id else t for t in head.tasks]
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1, "tasks": tasks,
            "updated_at": _now()})
        snap = self._commit(head, next_snapshot, context, {
            "command": "request_extraction", "task_id": str(task_id),
            "consent_id": str(consent_id),
            "draft_id": str(envelope.draft.draft_id)})
        # the draft becomes confirmable at the revision created by this commit
        stored = envelope.draft.model_copy(
            update={"case_revision": snap.revision})
        self.store.save_draft(stored)
        return snap

    def get_draft(self, draft_id: uuid.UUID):
        return self.store.get_draft(draft_id)

    def latest_draft(self, task_id: uuid.UUID):
        return self.store.latest_draft_for_task(task_id)

    def confirm_draft(self, task_id: uuid.UUID,
                      command: ConfirmDraft) -> CaseSnapshot:
        head, task = self._task(task_id)
        if task.state not in ("awaiting_material", "needs_confirmation"):
            raise WorkflowError(f"task is {task.state}; nothing to confirm")
        draft = self.store.get_draft(command.draft_id)
        if draft.task_id != task_id:
            raise WorkflowError("draft belongs to a different task")
        if draft.case_revision != head.revision:
            raise WorkflowError("draft is stale; request a new extraction")
        by_id = {o.observation_id: o for o in draft.observations}
        accepted: list[Observation] = []
        for oid in command.accepted_observation_ids:
            if oid not in by_id:
                raise WorkflowError(f"unknown observation {oid}")
            obs = by_id[oid]
            correction = command.corrections.get(oid) or {}
            if correction:
                obs = obs.model_copy(update={
                    "value": correction.get("value", obs.value),
                    "unit": correction.get("unit", obs.unit),
                    "note": ((obs.note or "") + " | operator correction").strip()})
                if obs.outcome == "value" and (obs.value is None
                                               or obs.unit is None):
                    raise WorkflowError("correction must keep value and unit")
            accepted.append(obs)
        for oid in command.unknown_observation_ids:
            if oid not in by_id:
                raise WorkflowError(f"unknown observation {oid}")
            base = by_id[oid]
            accepted.append(base.model_copy(update={
                "outcome": "unreadable", "value": None, "unit": None,
                "note": ((base.note or "") + " | marked unknown by operator").strip()}))
        evidence = EvidenceRecord(
            evidence_id=uuid.uuid4(), case_id=head.case_id, task_id=task_id,
            draft_id=draft.draft_id, observations=accepted,
            deviations=command.deviations, created_at=_now())
        comparisons = self._compare_evidence(head, task, evidence)
        assessment = self._assess(head, comparisons, evidence)
        updated = task.model_copy(update={"state": "submitted",
                                          "updated_at": _now()})
        tasks = [updated if t.task_id == task_id else t for t in head.tasks]
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1, "tasks": tasks,
            "active_task_id": None, "status": "ready",
            "evidence": list(head.evidence) + [evidence],
            "comparisons": list(head.comparisons) + comparisons,
            "assessment": assessment, "updated_at": _now()})
        return self._commit(head, next_snapshot, command.context, {
            "command": "confirm_draft", "task_id": str(task_id),
            "draft_id": str(draft.draft_id),
            "accepted": sorted(command.accepted_observation_ids),
            "unknown": sorted(command.unknown_observation_ids)})

    def apply_interpretation(self, case_id: uuid.UUID,
                             context: MutationContext,
                             consent_id: uuid.UUID,
                             evidence_ids: list[uuid.UUID],
                             gateway) -> CaseSnapshot:
        from .models import InterpretationRequest
        head = self.store.get(case_id)
        consent = self.store.get_consent(consent_id)
        if consent.case_id != case_id:
            raise WorkflowError("consent belongs to a different case")
        if "interpretation" not in consent.purposes:
            raise WorkflowError("consent does not permit interpretation")
        known = {e.evidence_id: e for e in head.evidence}
        selected = [known[eid] for eid in evidence_ids if eid in known]
        if not selected:
            raise WorkflowError("no known evidence selected")
        payload = [{
            "evidence_id": str(ev.evidence_id),
            "observations": [o.model_dump(mode="json")
                             for o in ev.observations],
            "comparisons": [c.model_dump(mode="json")
                            for c in head.comparisons
                            if c.human.evidence_id == ev.evidence_id],
        } for ev in selected]
        request = InterpretationRequest(
            case_id=case_id, case_revision=head.revision,
            evidence_ids=[e.evidence_id for e in selected],
            prompt_revision="p1")
        draft = gateway.interpret(request, consent,
                                  evidence_payload=payload)
        base = head.assessment
        version = (base.version + 1) if base else 1
        assessment = InvestigationAssessment(
            version=version, status=base.status if base else "unreviewed",
            explanation=draft.explanation or (base.explanation if base else ""),
            cited_evidence_ids=[str(e) for e in draft.cited_evidence_ids],
            alternatives=list(draft.alternatives),
            gaps=list(draft.gaps),
            next_action=draft.next_action,
            created_at=_now())
        next_snapshot = head.model_copy(update={
            "revision": head.revision + 1, "assessment": assessment,
            "updated_at": _now()})
        return self._commit(head, next_snapshot, context, {
            "command": "interpret", "consent_id": str(consent_id),
            "evidence_ids": sorted(str(e) for e in evidence_ids)})

    # -- projections ------------------------------------------------------
    def operator_view(self, task_id: uuid.UUID) -> OperatorTaskView:
        head, task = self._task(task_id)
        spec = task.spec
        try:
            source_path = self.artifacts.resolve(head.source.artifact_id)
        except Exception:
            source_path = None
        step_label = {0: "preparing", 1: "awaiting_material"}.get(
            task.step, "needs_confirmation")
        if task.state == "needs_confirmation":
            step_label = "needs_confirmation"
        return OperatorTaskView(
            task_id=task.task_id, kind=spec.kind, step=step_label,
            source_alias=f"source-{head.source.sha256[:8]}",
            interval_start_s=spec.interval_start_s,
            interval_end_s=spec.interval_end_s,
            copyable_location=str(source_path) if source_path else None,
            settings={**RX_SETTINGS,
                      "fft_size": spec.settings.get("fft_size", 8192)},
            instructions_zh=RX_INSTRUCTIONS,
            intake_accepts=["image/png", "image/jpeg", "application/json"])

    # -- helpers ----------------------------------------------------------
    def _compare_evidence(self, head: CaseSnapshot, task: ReviewTask,
                          evidence: EvidenceRecord) -> list[ComparisonResult]:
        metrics = (head.analysis.metrics if head.analysis else {}) or {}
        spectral = metrics.get("spectral")
        cutoff = spectral.get("cutoff_hz") if isinstance(spectral, dict) else None
        if cutoff is None or head.analysis is None:
            return []
        scope = self._engine_scope(head, task)
        if scope is None:
            return []
        engine = ScopedMeasurement(
            feature="hf_boundary", scope=scope, value=float(cutoff),
            unit="Hz", method="spectral_cutoff", version="0.4.0")
        out: list[ComparisonResult] = []
        for obs in evidence.observations:
            if "boundary" not in obs.feature and "hf" not in obs.feature:
                continue
            out.append(compare_scope(
                engine,
                ConfirmedObservation(evidence_id=evidence.evidence_id,
                                     observation=obs),
                human_scope=self._human_scope(head, task, obs)))
        return out

    def _engine_scope(self, head: CaseSnapshot, task: ReviewTask):
        candidates = head.analysis.candidate_scopes if head.analysis else []
        for scope in candidates:
            if (abs(scope.start_sample / scope.sample_rate
                    - task.spec.interval_start_s) < 0.01
                    and abs(scope.end_sample / scope.sample_rate
                            - task.spec.interval_end_s) < 0.01):
                return scope
        return None

    def _human_scope(self, head: CaseSnapshot, task: ReviewTask,
                     obs: Observation):
        if head.analysis is None or not head.analysis.candidate_scopes:
            return None
        base = head.analysis.candidate_scopes[0]
        return MeasurementScope(
            source_asset_id=base.source_asset_id,
            start_sample=base.start_sample, end_sample=base.end_sample,
            sample_rate=base.sample_rate,
            channel_selector=obs.channel if obs.channel else "mono",
            algorithm="spectral_cutoff", version="0.4.0",
            fft_size=8192, window="hann")

    def _assess(self, head: CaseSnapshot, comparisons,
                evidence: EvidenceRecord) -> InvestigationAssessment:
        status = "insufficient"
        notes = []
        if any(c.result == "conflicting" for c in comparisons):
            status = "conflicting"
            notes.append("人工测量与引擎测量不一致；两值均保留，需下一轮复核。")
        elif any(c.result == "consistent" for c in comparisons):
            status = "consistent"
            notes.append("人工测量与引擎测量在同区间同声道上一致（指示性证据）。")
        elif comparisons:
            notes.append("测量对象不同或读数不可比，未形成一致性结论。")
        else:
            notes.append("当前人工回传未提供可比较的数值。")
        if any(o.outcome == "unreadable" for o in evidence.observations):
            notes.append("存在无法读取的观察项，已保留为未知。")
        version = (head.assessment.version + 1) if head.assessment else 1
        return InvestigationAssessment(
            version=version, status=status, explanation=" ".join(notes),
            cited_evidence_ids=[evidence.evidence_id],
            alternatives=[], gaps=[], next_action=None, created_at=_now())

    def _task(self, task_id: uuid.UUID):
        for summary in self.store.list_cases():
            head = self.store.get(summary.case_id)
            match = [t for t in head.tasks if t.task_id == task_id]
            if match:
                return head, match[0]
        raise WorkflowError(f"unknown task {task_id}")

    def _commit(self, head: CaseSnapshot, next_snapshot: CaseSnapshot,
                context: MutationContext, command: dict) -> CaseSnapshot:
        if context.expected_revision != head.revision:
            raise StaleRevision(head.revision)
        return self.store.commit(head.case_id, head.revision,
                                 context.request_id, _payload_sha(command),
                                 next_snapshot)


def _require_state(state: str, allowed: tuple[str, ...], action: str) -> None:
    if state not in allowed:
        raise WorkflowError(f"action {action} not allowed from state {state}")


def _payload_sha(command: dict) -> str:
    blob = json.dumps(command, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()
