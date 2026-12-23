"""SLO Engine Service (Sprint F5.14).

Handles tenant-isolated SLO definitions, pure deterministic error budget calculations,
multi-window burn-rate metrics, data sufficiency checks, and transition-based idempotency.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.slo import ErrorBudgetEvaluationRecord, SLODefinitionRecord
from app.models.telemetry import TelemetryEvent
from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
from app.schemas.slo import SLODefinitionCreate
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import get_distributed_broker

logger = logging.getLogger(__name__)


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SloEngineService:
    """Service handling SLO definitions, error budget evaluations, and burn-rate computations."""

    @staticmethod
    def create_slo_definition(
        db: Session,
        organization_id: UUID,
        req: SLODefinitionCreate,
    ) -> SLODefinitionRecord:
        """Create a new tenant-isolated SLO definition."""
        # Uniqueness check: organization_id + slo_name
        existing = (
            db.query(SLODefinitionRecord)
            .filter(
                SLODefinitionRecord.organization_id == organization_id,
                SLODefinitionRecord.slo_name == req.slo_name,
            )
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SLO with name '{req.slo_name}' already exists for this tenant.",
            )

        now = datetime.now(timezone.utc)
        slo = SLODefinitionRecord(
            organization_id=organization_id,
            service_id=req.service_id,
            business_flow_id=req.business_flow_id,
            slo_name=req.slo_name,
            slo_type=req.slo_type.upper(),
            target_percentage=req.target_percentage,
            threshold_value=req.threshold_value,
            comparison_operator=req.comparison_operator,
            evaluation_window_minutes=req.evaluation_window_minutes,
            minimum_sample_count=req.minimum_sample_count,
            status="ACTIVE",
            version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(slo)
        db.commit()
        db.refresh(slo)

        # Cryptographic Audit Log
        AuditChainService.create_audit_entry(
            db=db,
            organization_id=organization_id,
            event_type="SLO_CREATED",
            description=f"Created SLO definition '{slo.slo_name}' (ID: {slo.id}) for target {slo.target_percentage}%.",
            actor="RootGuard Reliability Engine",
        )

        # Broadcast SSE event
        try:
            broker = get_distributed_broker()
            import asyncio
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(
                    broker.publish_event(
                        RootGuardEventEnvelope(
                            eventType=RootGuardEventType.SLO_CREATED,
                            entityType="SERVICE",
                            entityId=slo.service_id or "GENERAL",
                            organizationId=str(organization_id),
                            payload={
                                "slo_id": slo.id,
                                "slo_name": slo.slo_name,
                                "slo_type": slo.slo_type,
                                "target_percentage": slo.target_percentage,
                            },
                        )
                    )
                )
            except RuntimeError:
                pass
        except Exception as e:
            logger.warning(f"Failed to publish SLO_CREATED SSE event: {e}")

        return slo

    @staticmethod
    def _measure_events_in_window(
        events: List[TelemetryEvent],
        slo_type: str,
        threshold_value: Optional[float],
        comparison_operator: str,
    ) -> Tuple[int, int]:
        """Compute (total_events, bad_events) according to exact SLO type measurement semantics."""
        total_events = 0
        bad_events = 0

        for evt in events:
            if slo_type == "AVAILABILITY":
                total_events += 1
                status_code = getattr(evt, "status_code", None)
                error_count = getattr(evt, "error_count", None) or 0
                if status_code is not None:
                    if status_code >= 500:
                        bad_events += 1
                else:
                    if error_count > 0:
                        bad_events += 1

            elif slo_type == "LATENCY":
                latency = getattr(evt, "latency_ms", None)
                if latency is not None:
                    total_events += 1
                    target_thresh = threshold_value or 500.0
                    if latency > target_thresh:
                        bad_events += 1

            elif slo_type == "ERROR_RATE":
                req_cnt = getattr(evt, "request_count", None)
                err_cnt = getattr(evt, "error_count", None) or 0
                if req_cnt is not None and req_cnt > 1:
                    total_events += req_cnt
                    bad_events += min(req_cnt, err_cnt)
                else:
                    total_events += 1
                    if err_cnt > 0:
                        bad_events += 1

            elif slo_type == "CUSTOM":
                metric_val = getattr(evt, "metric_value", None) or getattr(evt, "latency_ms", None)
                if metric_val is not None:
                    total_events += 1
                    target_thresh = threshold_value or 0.0
                    op = comparison_operator
                    is_bad = False
                    if op in ["<=", "<="] and metric_val > target_thresh:
                        is_bad = True
                    elif op == "<" and metric_val >= target_thresh:
                        is_bad = True
                    elif op in [">=", "=>"] and metric_val < target_thresh:
                        is_bad = True
                    elif op == ">" and metric_val <= target_thresh:
                        is_bad = True
                    elif op == "==" and metric_val != target_thresh:
                        is_bad = True

                    if is_bad:
                        bad_events += 1

        return total_events, bad_events

    @staticmethod
    def evaluate_slo(
        db: Session,
        slo_id: str,
        organization_id: UUID,
    ) -> ErrorBudgetEvaluationRecord:
        """Perform a deterministic error budget and burn-rate evaluation for an SLO definition."""
        slo = (
            db.query(SLODefinitionRecord)
            .filter(
                SLODefinitionRecord.id == slo_id,
                SLODefinitionRecord.organization_id == organization_id,
            )
            .first()
        )
        if not slo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"SLO definition '{slo_id}' not found.",
            )

        now = datetime.now(timezone.utc)
        rolling_window_start = now - timedelta(minutes=slo.evaluation_window_minutes)
        short_window_start = now - timedelta(minutes=60)
        long_window_start = now - timedelta(minutes=360)

        # Base query for tenant telemetry events
        query = db.query(TelemetryEvent).filter(
            TelemetryEvent.organization_id == organization_id,
            TelemetryEvent.timestamp >= rolling_window_start,
        )
        if slo.service_id:
            query = query.filter(TelemetryEvent.service_id == slo.service_id)

        all_rolling_events = query.all()

        total_rolling, bad_rolling = SloEngineService._measure_events_in_window(
            events=all_rolling_events,
            slo_type=slo.slo_type,
            threshold_value=slo.threshold_value,
            comparison_operator=slo.comparison_operator,
        )

        # Fetch previous evaluation for transition-based idempotency
        prev_eval = (
            db.query(ErrorBudgetEvaluationRecord)
            .filter(
                ErrorBudgetEvaluationRecord.slo_id == slo_id,
                ErrorBudgetEvaluationRecord.organization_id == organization_id,
            )
            .order_by(ErrorBudgetEvaluationRecord.evaluated_at.desc())
            .first()
        )
        previous_status = prev_eval.budget_status if prev_eval else None

        # Data sufficiency check
        if total_rolling < slo.minimum_sample_count:
            eval_record = ErrorBudgetEvaluationRecord(
                organization_id=organization_id,
                slo_id=slo_id,
                total_events_measured=total_rolling,
                bad_events_measured=bad_rolling,
                allowed_failure_rate=round(1.0 - (slo.target_percentage / 100.0), 6),
                observed_failure_rate=0.0,
                remaining_budget_percentage=100.0,
                burn_rate_short_window=0.0,
                burn_rate_long_window=0.0,
                effective_burn_rate=0.0,
                previous_budget_status=previous_status,
                budget_status="INSUFFICIENT_DATA",
                evaluated_at=now,
            )
            db.add(eval_record)
            db.commit()
            db.refresh(eval_record)
            return eval_record

        # Allowed failure rate F
        allowed_failure_rate = round(1.0 - (slo.target_percentage / 100.0), 6)
        observed_failure_rate = round(bad_rolling / total_rolling, 6)

        consumed_ratio = observed_failure_rate / allowed_failure_rate if allowed_failure_rate > 0 else 0.0
        remaining_ratio = max(0.0, 1.0 - consumed_ratio)
        remaining_budget_percentage = round(remaining_ratio * 100.0, 2)

        # Multi-window burn rates
        short_events = [e for e in all_rolling_events if e.timestamp and _to_utc(e.timestamp) >= short_window_start]
        long_events = [e for e in all_rolling_events if e.timestamp and _to_utc(e.timestamp) >= long_window_start]

        tot_short, bad_short = SloEngineService._measure_events_in_window(
            short_events, slo.slo_type, slo.threshold_value, slo.comparison_operator
        )
        tot_long, bad_long = SloEngineService._measure_events_in_window(
            long_events, slo.slo_type, slo.threshold_value, slo.comparison_operator
        )

        p_short = bad_short / tot_short if tot_short > 0 else 0.0
        p_long = bad_long / tot_long if tot_long > 0 else 0.0

        burn_short = round(p_short / allowed_failure_rate, 2) if allowed_failure_rate > 0 else 0.0
        burn_long = round(p_long / allowed_failure_rate, 2) if allowed_failure_rate > 0 else 0.0
        effective_burn_rate = max(burn_short, burn_long)

        # State Classification
        if effective_burn_rate >= 14.4 or remaining_budget_percentage == 0.0:
            new_status = "EXHAUSTED"
        elif effective_burn_rate >= 6.0 or remaining_budget_percentage <= 10.0:
            new_status = "BREACHING"
        elif effective_burn_rate >= 1.0 or remaining_budget_percentage <= 20.0:
            new_status = "AT_RISK"
        else:
            new_status = "HEALTHY"

        eval_record = ErrorBudgetEvaluationRecord(
            organization_id=organization_id,
            slo_id=slo_id,
            total_events_measured=total_rolling,
            bad_events_measured=bad_rolling,
            allowed_failure_rate=allowed_failure_rate,
            observed_failure_rate=observed_failure_rate,
            remaining_budget_percentage=remaining_budget_percentage,
            burn_rate_short_window=burn_short,
            burn_rate_long_window=burn_long,
            effective_burn_rate=effective_burn_rate,
            previous_budget_status=previous_status,
            budget_status=new_status,
            evaluated_at=now,
        )
        db.add(eval_record)
        db.commit()
        db.refresh(eval_record)

        # Transition-Based Idempotency Filter: Trigger notifications/actions ONLY on state transition
        if previous_status != new_status:
            from app.services.reliability_policy_engine import ReliabilityPolicyEngine
            ReliabilityPolicyEngine.evaluate_policy_triggers(
                db=db,
                organization_id=organization_id,
                eval_record=eval_record,
                slo=slo,
            )

        return eval_record
