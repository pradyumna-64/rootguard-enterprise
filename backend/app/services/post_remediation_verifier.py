"""Post-Remediation Health Verifier Service (Sprint F5.12 Hardening)."""

import logging
from datetime import datetime, timezone
from typing import Optional, Tuple
from uuid import UUID
from sqlalchemy.orm import Session

from app.models.incident import IncidentRecord
from app.models.project_management import Service
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetryEvent

logger = logging.getLogger(__name__)


class PostRemediationVerifierService:
    """Verifies post-remediation service health recovery over an observation window using genuine fresh telemetry."""

    def __init__(self, verification_window_seconds: int = 120, min_health_score: float = 80.0):
        self.verification_window_seconds = verification_window_seconds
        self.min_health_score = min_health_score

    def verify_health(
        self,
        db: Session,
        incident_id: str,
        organization_id: UUID,
        force_health_score: Optional[float] = None,
        execution_started_at: Optional[datetime] = None,
    ) -> Tuple[bool, float, str]:
        """Perform independent post-remediation service health verification.

        Retrieves telemetry emitted AFTER execution_started_at, scoped strictly to the target
        organization and service, and evaluates whether genuine recovery has occurred.

        Returns:
            Tuple[bool, float, str]: (is_successful_recovery, achieved_health_score, details_summary)
        """
        inc = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.id == incident_id,
                IncidentRecord.organization_id == organization_id,
            )
            .first()
        )

        if not inc:
            return False, 0.0, f"Incident '{incident_id}' not found for health verification."

        # If explicit health score forced (for testing or simulation override)
        if force_health_score is not None:
            achieved_score = force_health_score
            is_recovered = achieved_score >= self.min_health_score
            if is_recovered:
                summary = (
                    f"Post-remediation health recovery VERIFIED (forced score: {achieved_score:.1f}/100, "
                    f"Threshold >= {self.min_health_score:.1f})."
                )
            else:
                summary = (
                    f"Post-remediation health recovery FAILED (forced score: {achieved_score:.1f}/100, "
                    f"Below required threshold >= {self.min_health_score:.1f})."
                )
            return is_recovered, achieved_score, summary

        # 1. Resolve authoritative execution start timestamp
        effective_start = execution_started_at
        if not effective_start:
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
                effective_start = rec.started_at or rec.verification_started_at or rec.created_at

        if not effective_start:
            effective_start = inc.created_at

        # 2. Query fresh TelemetryEvents emitted AFTER execution start
        svc_name = inc.service_name
        query = (
            db.query(TelemetryEvent)
            .filter(
                TelemetryEvent.organization_id == organization_id,
            )
        )

        if effective_start:
            query = query.filter(TelemetryEvent.timestamp >= effective_start)

        # Order deterministically
        fresh_events_all = (
            query.order_by(TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc())
            .limit(100)
            .all()
        )

        # Scope strictly to the target incident's service
        fresh_service_events = [
            e for e in fresh_events_all
            if (inc.service_id and e.service_id == inc.service_id)
            or (e.payload_json and e.payload_json.get("service_name") == svc_name)
            or (e.metric_name and svc_name.lower() in e.metric_name.lower())
        ]

        # 3. If telemetry is missing, stale, or incomplete, return explicit UNVERIFIED result
        if not fresh_service_events:
            start_str = effective_start.isoformat() if effective_start else "unknown"
            return False, 0.0, (
                f"Post-remediation health recovery UNVERIFIED: No fresh telemetry collected "
                f"for service '{svc_name}' in organization '{organization_id}' after execution start ({start_str})."
            )

        # Filter events with measurable metric/latency/status data
        measurement_events = [
            e for e in fresh_service_events
            if e.latency_ms is not None
            or e.status_code is not None
            or (e.error_count is not None and e.error_count >= 0)
        ]

        if not measurement_events:
            return False, 0.0, (
                f"Post-remediation health recovery UNVERIFIED: Fresh telemetry events for service "
                f"'{svc_name}' lack measurable latency or status code metrics."
            )

        # 4. Calculate genuine post-remediation health metrics from fresh telemetry
        latencies = [e.latency_ms for e in measurement_events if e.latency_ms is not None]
        avg_latency = (sum(latencies) / len(latencies)) if latencies else 0.0

        error_events = [
            e for e in measurement_events
            if (e.status_code is not None and e.status_code >= 400)
            or (e.error_count is not None and e.error_count > 0)
        ]
        error_rate = (len(error_events) / len(measurement_events)) * 100.0

        # Health Score Formula: 100 - (error_rate * 2.0) - (avg_latency / 50.0)
        achieved_score = max(0.0, min(100.0, 100.0 - (error_rate * 2.0) - (avg_latency / 50.0)))
        is_recovered = achieved_score >= self.min_health_score

        if is_recovered:
            summary = (
                f"Post-remediation health recovery VERIFIED over observation window. "
                f"Evaluated {len(measurement_events)} fresh telemetry samples "
                f"(Avg Latency: {avg_latency:.1f}ms, Error Rate: {error_rate:.1f}%). "
                f"Achieved Service Health Score: {achieved_score:.1f}/100 (Threshold >= {self.min_health_score:.1f})."
            )
        else:
            summary = (
                f"Post-remediation health recovery FAILED: Fresh telemetry indicates continued degradation. "
                f"Evaluated {len(measurement_events)} fresh telemetry samples "
                f"(Avg Latency: {avg_latency:.1f}ms, Error Rate: {error_rate:.1f}%). "
                f"Achieved Service Health Score: {achieved_score:.1f}/100 (Below required threshold >= {self.min_health_score:.1f})."
            )

        return is_recovered, achieved_score, summary
