"""Post-Remediation Health Verifier Service (Sprint F5.12 & Stage 1A.2.2 Durable Evaluation)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import logging
from typing import List, Optional, Tuple
from uuid import UUID
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.incident import IncidentRecord
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetryEvent

logger = logging.getLogger(__name__)

_SERVICE_SCOPED_FETCH_LIMIT = 500
_LEGACY_FALLBACK_BATCH_SIZE = 250
_LEGACY_FALLBACK_MAX_BATCHES = 20


class VerificationOutcome(str, Enum):
    """Explicit post-remediation verification outcome contract."""

    VERIFIED_PASS = "VERIFIED_PASS"
    VERIFIED_FAIL = "VERIFIED_FAIL"
    UNVERIFIED_PENDING = "UNVERIFIED_PENDING"
    UNVERIFIED_TIMEOUT = "UNVERIFIED_TIMEOUT"


@dataclass(frozen=True)
class VerificationEvaluationResult:
    """Structured result of evaluating fresh post-remediation telemetry within a bounded window."""

    outcome: VerificationOutcome
    health_score: Optional[float]
    sample_count: int
    healthy_count: int
    degraded_count: int
    error_rate: Optional[float]
    avg_latency_ms: Optional[float]
    summary: str
    window_start: Optional[datetime]
    window_end: Optional[datetime]
    evaluated_at: datetime
    total_requests: int = 0
    malformed_count: int = 0
    finalized: bool = False


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive datetimes (e.g. from SQLite) to timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_target_service_event(event: TelemetryEvent, inc: IncidentRecord) -> bool:
    """Match TelemetryEvent strictly to the incident's target service without substring bleed."""
    if inc.service_id is not None and event.service_id is not None:
        return str(event.service_id) == str(inc.service_id)

    svc_name = (inc.service_name or "").strip().lower()
    if event.payload_json and event.payload_json.get("service_name") is not None:
        return str(event.payload_json.get("service_name", "")).strip().lower() == svc_name

    return False


def _extract_event_volume_and_errors(
    event: TelemetryEvent,
) -> Tuple[Optional[int], Optional[int], Optional[str]]:
    """Validate and extract `(requests, errors, malformed_reason)` from a TelemetryEvent.

    Counter rules:
        - If `request_count` is supplied, it must be > 0.
        - If `error_count` is supplied, it must be >= 0.
        - If both are supplied, `error_count` must not exceed `request_count`, and
          `(request_count, error_count)` is used directly without double-counting `status_code`.
        - When `request_count > 1` with missing `error_count`, the bucket is treated as malformed
          rather than assuming HTTP status represents the whole batch.
        - Events without usable aggregate counters use single-request (`1`) HTTP-status fallback
          (and any supplied positive `error_count` without `request_count` stays degraded as `1/1`).
    """
    req_count = event.request_count
    err_count = event.error_count
    status_code = event.status_code

    if req_count is not None and req_count <= 0:
        return None, None, f"non-positive request_count={req_count}"

    if err_count is not None and err_count < 0:
        return None, None, f"negative error_count={err_count}"

    if req_count is not None and err_count is not None:
        if err_count > req_count:
            return None, None, f"error_count={err_count} exceeds request_count={req_count}"
        return int(req_count), int(err_count), None

    if req_count is not None:
        if req_count == 1:
            is_http_err = status_code is not None and status_code >= 400
            return 1, (1 if is_http_err else 0), None
        return None, None, f"missing error_count for multi-request event request_count={req_count}"

    if err_count is not None and err_count > 0:
        # Missing batch denominator cannot produce a fractional rate, and must never pass as healthy.
        return 1, 1, None

    is_http_err = status_code is not None and status_code >= 400
    return 1, (1 if is_http_err else 0), None


class PostRemediationVerifierService:
    """Verifies post-remediation service health recovery over a bounded observation window."""

    def __init__(
        self,
        verification_window_seconds: Optional[int] = None,
        min_health_score: float = 80.0,
        min_samples: Optional[int] = None,
        min_request_volume: Optional[int] = None,
    ):
        configured_window = getattr(settings, "REMEDIATION_VERIFICATION_WINDOW_SECONDS", 120)
        configured_samples = getattr(settings, "REMEDIATION_VERIFICATION_MIN_SAMPLES", 3)
        configured_volume = getattr(settings, "REMEDIATION_VERIFICATION_MIN_REQUEST_VOLUME", 3)
        self.verification_window_seconds = (
            verification_window_seconds if verification_window_seconds is not None else int(configured_window)
        )
        self.min_health_score = min_health_score
        # Require both multiple independent events and sufficient represented requests before pass/fail.
        self.min_samples = max(1, int(min_samples if min_samples is not None else configured_samples))
        self.min_request_volume = max(
            1, int(min_request_volume if min_request_volume is not None else configured_volume)
        )

    def _classify_and_score_sample(self, event: TelemetryEvent) -> Tuple[float, bool]:
        """Compute individual event health score (0-100) using request-weighted error semantics."""
        reqs, errs, malformed_reason = _extract_event_volume_and_errors(event)
        if malformed_reason is not None or reqs is None or errs is None:
            return 0.0, False

        sample_error_pct = (errs / reqs) * 100.0
        latency_penalty = (event.latency_ms / 50.0) if event.latency_ms is not None else 0.0
        sample_score = max(0.0, min(100.0, 100.0 - (sample_error_pct * 2.0) - latency_penalty))
        return sample_score, sample_score >= self.min_health_score

    def _load_target_service_events(
        self,
        db: Session,
        inc: IncidentRecord,
        organization_id: UUID,
        eff_start: Optional[datetime],
    ) -> List[TelemetryEvent]:
        """Load candidate events without cross-service LIMIT starvation.

        When `inc.service_id` is available, filter by `TelemetryEvent.service_id == inc.service_id`
        in SQL before applying `LIMIT 500`, and scan legacy `service_id IS NULL` rows boundedly.
        For legacy incidents without `service_id`, scan bounded batches ordered newest-first,
        stopping early once batch receipt timestamps predate `eff_start`.
        """
        candidates: List[TelemetryEvent] = []

        if inc.service_id is not None:
            service_rows: List[TelemetryEvent] = (
                db.query(TelemetryEvent)
                .filter(
                    TelemetryEvent.organization_id == organization_id,
                    TelemetryEvent.service_id == inc.service_id,
                )
                .order_by(
                    TelemetryEvent.created_at.desc(),
                    TelemetryEvent.timestamp.desc(),
                    TelemetryEvent.id.desc(),
                )
                .limit(_SERVICE_SCOPED_FETCH_LIMIT)
                .all()
            )
            candidates.extend(service_rows)
            legacy_filter = TelemetryEvent.service_id.is_(None)
        else:
            legacy_filter = None

        seen_ids = {ev.id for ev in candidates}
        for batch_idx in range(_LEGACY_FALLBACK_MAX_BATCHES):
            query = db.query(TelemetryEvent).filter(TelemetryEvent.organization_id == organization_id)
            if legacy_filter is not None:
                query = query.filter(legacy_filter)

            batch: List[TelemetryEvent] = (
                query.order_by(
                    TelemetryEvent.created_at.desc(),
                    TelemetryEvent.timestamp.desc(),
                    TelemetryEvent.id.desc(),
                )
                .offset(batch_idx * _LEGACY_FALLBACK_BATCH_SIZE)
                .limit(_LEGACY_FALLBACK_BATCH_SIZE)
                .all()
            )
            if not batch:
                break

            reached_pre_window = False
            for ev in batch:
                if ev.id not in seen_ids:
                    seen_ids.add(ev.id)
                    candidates.append(ev)
                ev_created = _to_utc(getattr(ev, "created_at", None))
                if eff_start is not None and ev_created is not None and ev_created < eff_start:
                    reached_pre_window = True

            if reached_pre_window or len(batch) < _LEGACY_FALLBACK_BATCH_SIZE:
                break

        candidates.sort(
            key=lambda e: (
                _to_utc(getattr(e, "created_at", None)) or datetime.min.replace(tzinfo=timezone.utc),
                _to_utc(getattr(e, "timestamp", None)) or datetime.min.replace(tzinfo=timezone.utc),
                str(getattr(e, "id", "")),
            )
        )
        return candidates

    def evaluate_verification_window(
        self,
        db: Session,
        incident_id: str,
        organization_id: UUID,
        window_start: Optional[datetime] = None,
        window_end: Optional[datetime] = None,
        evaluated_at: Optional[datetime] = None,
    ) -> VerificationEvaluationResult:
        """Evaluate fresh post-remediation telemetry within `[window_start, min(window_end, evaluated_at)]`.

        Timestamp trust model:
            - `TelemetryEvent.created_at` (server receipt) and `TelemetryEvent.timestamp` (client event time)
              must both be present (non-null).
            - Both must satisfy `>= window_start` and `<= min(window_end, evaluated_at)`.

        Evidence & scoring rules:
            1. Missing, out-of-window, future-dated, or wrong-service events are excluded.
            2. Malformed counter combinations are never converted to healthy evidence and prevent `VERIFIED_PASS`.
            3. Requires both `sample_count >= min_samples` and `total_requests >= min_request_volume`.
            4. Contradictory evidence (`healthy_count > 0` and `degraded_count > 0`) cannot pass.
            5. Overall `error_rate` is `sum(valid_errors) / sum(valid_requests) * 100.0` (single-request
               HTTP-status fallback for unbatched events; `status_code` is never added atop `error_count`).
        """
        now = _to_utc(evaluated_at) or datetime.now(timezone.utc)
        eff_start = _to_utc(window_start)
        eff_end = _to_utc(window_end)

        inc = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.id == incident_id,
                IncidentRecord.organization_id == organization_id,
            )
            .first()
        )
        if not inc:
            missing_expired = eff_end is not None and now >= eff_end
            return VerificationEvaluationResult(
                outcome=(
                    VerificationOutcome.UNVERIFIED_TIMEOUT
                    if missing_expired
                    else VerificationOutcome.UNVERIFIED_PENDING
                ),
                health_score=None,
                sample_count=0,
                healthy_count=0,
                degraded_count=0,
                error_rate=None,
                avg_latency_ms=None,
                summary=f"Incident '{incident_id}' not found for health verification.",
                window_start=eff_start,
                window_end=eff_end,
                evaluated_at=now,
            )

        if eff_start is None:
            rec = (
                db.query(RemediationExecutionRecord)
                .filter(
                    RemediationExecutionRecord.incident_id == incident_id,
                    RemediationExecutionRecord.organization_id == organization_id,
                )
                .order_by(RemediationExecutionRecord.created_at.desc())
                .first()
            )
            if rec:
                eff_start = _to_utc(rec.verification_started_at or rec.started_at or rec.created_at)
                if eff_end is None:
                    eff_end = _to_utc(rec.verification_deadline_at)
            if eff_start is None:
                eff_start = _to_utc(inc.created_at)

        if eff_end is None and eff_start is not None:
            eff_end = eff_start + timedelta(seconds=self.verification_window_seconds)

        is_expired = eff_end is not None and now >= eff_end
        upper_bound = min(eff_end, now) if eff_end is not None else now
        svc_name = inc.service_name

        candidate_events = self._load_target_service_events(
            db=db,
            inc=inc,
            organization_id=organization_id,
            eff_start=eff_start,
        )

        window_events: List[TelemetryEvent] = []
        for event in candidate_events:
            if not _is_target_service_event(event, inc):
                continue
            ev_created = _to_utc(getattr(event, "created_at", None))
            ev_ts = _to_utc(getattr(event, "timestamp", None))
            if ev_created is None or ev_ts is None:
                continue
            if eff_start is not None and (ev_created < eff_start or ev_ts < eff_start):
                continue
            if ev_created > upper_bound or ev_ts > upper_bound:
                continue
            window_events.append(event)

        measurement_events = [
            e
            for e in window_events
            if e.latency_ms is not None
            or e.status_code is not None
            or e.error_count is not None
            or e.request_count is not None
        ]

        valid_samples: List[Tuple[TelemetryEvent, int, int]] = []
        malformed_reasons: List[str] = []
        for ev in measurement_events:
            reqs, errs, malformed_reason = _extract_event_volume_and_errors(ev)
            if malformed_reason is not None or reqs is None or errs is None:
                malformed_reasons.append(malformed_reason or "invalid telemetry counters")
            else:
                valid_samples.append((ev, reqs, errs))

        start_str = eff_start.isoformat() if eff_start else "unknown"
        end_str = eff_end.isoformat() if eff_end else "unbounded"

        healthy_count = 0
        degraded_count = 0
        for ev, _, _ in valid_samples:
            _, sample_healthy = self._classify_and_score_sample(ev)
            if sample_healthy:
                healthy_count += 1
            else:
                degraded_count += 1

        total_requests = sum(reqs for _, reqs, _ in valid_samples)
        total_errors = sum(errs for _, _, errs in valid_samples)

        if malformed_reasons:
            outcome = (
                VerificationOutcome.UNVERIFIED_TIMEOUT
                if is_expired
                else VerificationOutcome.UNVERIFIED_PENDING
            )
            return VerificationEvaluationResult(
                outcome=outcome,
                health_score=None,
                sample_count=len(valid_samples),
                healthy_count=healthy_count,
                degraded_count=degraded_count,
                error_rate=None,
                avg_latency_ms=None,
                summary=(
                    f"Post-remediation health recovery {outcome.value}: Malformed telemetry counters detected "
                    f"({'; '.join(malformed_reasons[:3])}) for service '{svc_name}' in window [{start_str}, {end_str}]."
                ),
                window_start=eff_start,
                window_end=eff_end,
                evaluated_at=now,
                total_requests=total_requests,
                malformed_count=len(malformed_reasons),
            )

        if len(valid_samples) < self.min_samples or total_requests < self.min_request_volume:
            outcome = (
                VerificationOutcome.UNVERIFIED_TIMEOUT
                if is_expired
                else VerificationOutcome.UNVERIFIED_PENDING
            )
            if not window_events:
                reason = "No fresh telemetry collected"
            elif not measurement_events:
                reason = "Fresh telemetry events lack measurable latency/status/error metrics"
            else:
                reason = (
                    f"Insufficient fresh evidence ({len(valid_samples)}/{self.min_samples} samples, "
                    f"{total_requests}/{self.min_request_volume} requests)"
                )
            return VerificationEvaluationResult(
                outcome=outcome,
                health_score=None,
                sample_count=len(valid_samples),
                healthy_count=healthy_count,
                degraded_count=degraded_count,
                error_rate=None,
                avg_latency_ms=None,
                summary=(
                    f"Post-remediation health recovery {outcome.value}: {reason} for service "
                    f"'{svc_name}' in organization '{organization_id}' within window [{start_str}, {end_str}]."
                ),
                window_start=eff_start,
                window_end=eff_end,
                evaluated_at=now,
                total_requests=total_requests,
                malformed_count=0,
            )

        lat_weighted_sum = sum(ev.latency_ms * reqs for ev, reqs, _ in valid_samples if ev.latency_ms is not None)
        lat_weight_total = sum(reqs for ev, reqs, _ in valid_samples if ev.latency_ms is not None)
        avg_latency = (lat_weighted_sum / lat_weight_total) if lat_weight_total > 0 else 0.0
        error_rate = (total_errors / total_requests) * 100.0
        achieved_score = max(0.0, min(100.0, 100.0 - (error_rate * 2.0) - (avg_latency / 50.0)))

        # Contradictory evidence (mixed healthy and degraded samples) must not be masked by an unweighted mean.
        if healthy_count > 0 and degraded_count > 0:
            outcome = (
                VerificationOutcome.UNVERIFIED_TIMEOUT
                if is_expired
                else VerificationOutcome.UNVERIFIED_PENDING
            )
            return VerificationEvaluationResult(
                outcome=outcome,
                health_score=None,
                sample_count=len(valid_samples),
                healthy_count=healthy_count,
                degraded_count=degraded_count,
                error_rate=error_rate,
                avg_latency_ms=avg_latency,
                summary=(
                    f"Post-remediation health recovery {outcome.value}: Contradictory telemetry in window "
                    f"({healthy_count} healthy, {degraded_count} degraded samples); stabilization not confirmed."
                ),
                window_start=eff_start,
                window_end=eff_end,
                evaluated_at=now,
                total_requests=total_requests,
                malformed_count=0,
            )

        if degraded_count > 0 or achieved_score < self.min_health_score:
            return VerificationEvaluationResult(
                outcome=VerificationOutcome.VERIFIED_FAIL,
                health_score=achieved_score,
                sample_count=len(valid_samples),
                healthy_count=healthy_count,
                degraded_count=degraded_count,
                error_rate=error_rate,
                avg_latency_ms=avg_latency,
                summary=(
                    f"Post-remediation health recovery FAILED: Fresh telemetry indicates continued degradation. "
                    f"Evaluated {len(valid_samples)} fresh samples across {total_requests} requests "
                    f"(Avg Latency: {avg_latency:.1f}ms, Error Rate: {error_rate:.1f}%). "
                    f"Achieved Service Health Score: {achieved_score:.1f}/100 (Below required threshold >= {self.min_health_score:.1f})."
                ),
                window_start=eff_start,
                window_end=eff_end,
                evaluated_at=now,
                total_requests=total_requests,
                malformed_count=0,
            )

        return VerificationEvaluationResult(
            outcome=VerificationOutcome.VERIFIED_PASS,
            health_score=achieved_score,
            sample_count=len(valid_samples),
            healthy_count=healthy_count,
            degraded_count=degraded_count,
            error_rate=error_rate,
            avg_latency_ms=avg_latency,
            summary=(
                f"Post-remediation health recovery VERIFIED over observation window. "
                f"Evaluated {len(valid_samples)} fresh samples across {total_requests} requests "
                f"(Avg Latency: {avg_latency:.1f}ms, Error Rate: {error_rate:.1f}%). "
                f"Achieved Service Health Score: {achieved_score:.1f}/100 (Threshold >= {self.min_health_score:.1f})."
            ),
            window_start=eff_start,
            window_end=eff_end,
            evaluated_at=now,
            total_requests=total_requests,
            malformed_count=0,
        )

    def verify_health(
        self,
        db: Session,
        incident_id: str,
        organization_id: UUID,
        execution_started_at: Optional[datetime] = None,
        verification_deadline_at: Optional[datetime] = None,
        evaluated_at: Optional[datetime] = None,
    ) -> Tuple[bool, float, str]:
        """Backward-compatible wrapper returning `(is_recovered, achieved_score_or_0, summary)`."""
        decision = self.evaluate_verification_window(
            db=db,
            incident_id=incident_id,
            organization_id=organization_id,
            window_start=execution_started_at,
            window_end=verification_deadline_at,
            evaluated_at=evaluated_at,
        )
        score = decision.health_score if decision.health_score is not None else 0.0
        return decision.outcome == VerificationOutcome.VERIFIED_PASS, score, decision.summary
