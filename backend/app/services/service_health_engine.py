"""Service Health Engine Service for Sprint 4.2.2.

Evaluates service health, tracks SLA budgets, computes sliding window P95 latency and error rates,
applies EMA score smoothing, detects active violations, and emits immutable ServiceHealthContext DTOs.
"""

import math
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.repositories.project_management import ServiceRepository
from app.schemas.telemetry import (
    BusinessFlowContext,
    ScoreTrend,
    ServiceHealthContext,
    ServiceHealthStatus,
    SLABudgetStatus,
)


class SlidingWindowAccumulator:
    """Thread-safe time-bucketed sliding window accumulator for service telemetry metrics."""

    def __init__(self, window_seconds: int = 60, timeout_seconds: int = 180):
        self.window_seconds = window_seconds
        self.timeout_seconds = timeout_seconds
        self.lock = threading.RLock()
        self.samples = deque()  # stores tuple: (timestamp_epoch: float, latency_ms: float, is_error: bool)
        self.last_seen_epoch: Optional[float] = None
        self.previous_smoothed_score: Optional[float] = None
        self.previous_evaluated_at: Optional[datetime] = None

    def add_sample(self, timestamp_epoch: float, latency_ms: float, is_error: bool) -> None:
        with self.lock:
            self.samples.append((timestamp_epoch, latency_ms, is_error))
            if self.last_seen_epoch is None or timestamp_epoch > self.last_seen_epoch:
                self.last_seen_epoch = timestamp_epoch
            self._evict_expired(timestamp_epoch)

    def _evict_expired(self, current_epoch: float) -> None:
        cutoff = current_epoch - self.window_seconds
        while self.samples and self.samples[0][0] < cutoff:
            self.samples.popleft()

    def is_stale(self, current_epoch: float) -> bool:
        with self.lock:
            if self.last_seen_epoch is None:
                return True
            return (current_epoch - self.last_seen_epoch) > self.timeout_seconds

    def get_metrics(self, current_epoch: float) -> Tuple[float, float, float, int]:
        """Returns (p95_latency_ms, error_rate_pct, throughput_rpm, total_samples)."""
        with self.lock:
            self._evict_expired(current_epoch)
            if not self.samples:
                return 0.0, 0.0, 0.0, 0

            latencies = [s[1] for s in self.samples]
            errors = sum(1 for s in self.samples if s[2])
            total = len(self.samples)

            # P95 percentile calculation (nearest rank)
            latencies.sort()
            p95_idx = int(math.ceil(0.95 * total)) - 1
            p95_idx = max(0, min(p95_idx, total - 1))
            p95_latency = latencies[p95_idx]

            error_rate_pct = (errors / total) * 100.0
            throughput_rpm = (total / float(self.window_seconds)) * 60.0

            return p95_latency, error_rate_pct, throughput_rpm, total


class ServiceHealthEngineService:
    """Core Service Health Engine evaluating real-time service operational state."""

    # Thread-safe global accumulators per service
    _accumulators: Dict[UUID, SlidingWindowAccumulator] = {}
    _acc_lock = threading.RLock()

    DEFAULT_SLA_LATENCY_MS: float = 250.0
    EMA_ALPHA: float = 0.3  # Smoothing factor

    def __init__(self, db: Session):
        self.db = db
        self.service_repo = ServiceRepository(db)

    @classmethod
    def get_accumulator(cls, service_id: UUID, window_seconds: int = 60, timeout_seconds: int = 180) -> SlidingWindowAccumulator:
        with cls._acc_lock:
            if service_id not in cls._accumulators:
                cls._accumulators[service_id] = SlidingWindowAccumulator(
                    window_seconds=window_seconds, timeout_seconds=timeout_seconds
                )
            return cls._accumulators[service_id]

    @classmethod
    def clear_accumulators(cls) -> None:
        with cls._acc_lock:
            cls._accumulators.clear()

    def evaluate_service_health(
        self,
        flow_context: BusinessFlowContext,
        latency_ms: Optional[float] = None,
        status_code: Optional[int] = None,
        is_error: Optional[bool] = None,
        event_timestamp: Optional[datetime] = None,
    ) -> ServiceHealthContext:
        """Evaluate real-time ServiceHealthContext DTO."""

        now_dt = event_timestamp or datetime.now(timezone.utc)
        now_epoch = now_dt.timestamp()

        # Determine error flag from HTTP status or explicit is_error
        error_flag = bool(is_error)
        if status_code is not None and status_code >= 500:
            error_flag = True

        cur_latency = latency_ms if latency_ms is not None else 0.0

        # Accumulator update
        acc = self.get_accumulator(flow_context.service_id)
        if latency_ms is not None or status_code is not None or is_error is not None:
            acc.add_sample(now_epoch, cur_latency, error_flag)

        # Stale telemetry heartbeat check
        if acc.is_stale(now_epoch) and len(acc.samples) == 0:
            return self._build_unknown_context(flow_context, now_dt, reason="HEARTBEAT_TIMEOUT")

        # 1. Resolve SLA target (Canonical SLA Source Hierarchy)
        target_sla = self._resolve_target_sla(flow_context)

        # 2. Extract windowed operational metrics
        p95_latency, error_rate_pct, throughput_rpm, sample_count = acc.get_metrics(now_epoch)
        if sample_count == 0 and cur_latency > 0:
            p95_latency = cur_latency
            if error_flag:
                error_rate_pct = 100.0
            throughput_rpm = 60.0

        # 3. Calculate Component Penalties
        latency_penalty, sla_status, latency_violations = self._eval_latency_penalty(
            p95_latency=p95_latency, target_sla=target_sla
        )

        error_penalty, error_violations = self._eval_error_penalty(error_rate_pct=error_rate_pct)

        crit_weight = self._get_criticality_weight(flow_context.node_criticality)

        # 4. Compute Raw Health Score (0.0 to 100.0)
        total_penalty = crit_weight * (latency_penalty + error_penalty)
        raw_score = max(0.0, min(100.0, 100.0 - total_penalty))

        # 5. Apply Exponential Moving Average (EMA) Smoothing
        with acc.lock:
            if acc.previous_smoothed_score is None:
                smoothed_score = raw_score
            else:
                smoothed_score = (self.EMA_ALPHA * raw_score) + ((1.0 - self.EMA_ALPHA) * acc.previous_smoothed_score)
            
            # Trend calculation
            prev_score = acc.previous_smoothed_score or smoothed_score
            acc.previous_smoothed_score = smoothed_score
            acc.previous_evaluated_at = now_dt

        delta_5m = round(smoothed_score - prev_score, 2)
        if delta_5m > 1.0:
            trend = ScoreTrend.IMPROVING
        elif delta_5m < -1.0:
            trend = ScoreTrend.DEGRADED
        else:
            trend = ScoreTrend.STABLE

        # 6. Classify Health State
        health_status, state_violations = self._classify_health_status(
            smoothed_score=smoothed_score,
            error_rate_pct=error_rate_pct,
            p95_latency=p95_latency,
            target_sla=target_sla,
        )

        active_violations = sorted(list(set(latency_violations + error_violations + state_violations)))

        return ServiceHealthContext(
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            health_status=health_status,
            health_score=round(smoothed_score, 2),
            raw_health_score=round(raw_score, 2),
            sla_status=sla_status,
            latency_current_ms=round(cur_latency, 2),
            latency_p95_ms=round(p95_latency, 2),
            error_rate_pct=round(error_rate_pct, 2),
            throughput_rpm=round(throughput_rpm, 2),
            score_trend=trend,
            score_delta_5m=delta_5m,
            active_violations=active_violations,
            node_criticality=flow_context.node_criticality,
            evaluated_at=now_dt,
        )

    def _resolve_target_sla(self, flow_context: BusinessFlowContext) -> float:
        """Resolve SLA latency threshold via hierarchy."""
        if flow_context.node_sla_latency_ms is not None and flow_context.node_sla_latency_ms > 0:
            return flow_context.node_sla_latency_ms

        service = self.service_repo.get_by_id(flow_context.service_id)
        service_sla = getattr(service, "sla_max_latency_ms", None) if service else None
        if service_sla is not None and service_sla > 0:
            return float(service_sla)

        if flow_context.flow_sla_max_latency_ms is not None and flow_context.flow_sla_max_latency_ms > 0:
            return flow_context.flow_sla_max_latency_ms

        return self.DEFAULT_SLA_LATENCY_MS

    def _eval_latency_penalty(
        self, p95_latency: float, target_sla: float
    ) -> Tuple[float, SLABudgetStatus, List[str]]:
        violations = []
        if p95_latency <= target_sla:
            return 0.0, SLABudgetStatus.COMPLIANT, violations

        ratio = (p95_latency - target_sla) / target_sla

        if p95_latency <= 1.5 * target_sla:
            penalty = 15.0 * ratio
            status = SLABudgetStatus.WARNING
            violations.append("LATENCY_SLA_WARNING")
        else:
            penalty = min(50.0, 25.0 + (35.0 * ratio))
            status = SLABudgetStatus.VIOLATED
            violations.append("LATENCY_SLA_VIOLATED")

        return penalty, status, violations

    def _eval_error_penalty(self, error_rate_pct: float) -> Tuple[float, List[str]]:
        violations = []
        if error_rate_pct <= 1.0:
            return 0.0, violations

        if error_rate_pct <= 5.0:
            penalty = 20.0 * (error_rate_pct / 100.0) * 100.0  # proportional
            violations.append("ELEVATED_ERROR_RATE")
        else:
            penalty = min(60.0, 30.0 + (1.5 * error_rate_pct))
            violations.append("HIGH_ERROR_RATE")

        return penalty, violations

    def _get_criticality_weight(self, criticality: str) -> float:
        crit_upper = (criticality or "MEDIUM").upper()
        if crit_upper == "MISSION_CRITICAL":
            return 1.25
        elif crit_upper == "HIGH":
            return 1.0
        elif crit_upper == "MEDIUM":
            return 0.85
        elif crit_upper == "LOW":
            return 0.7
        return 1.0

    def _classify_health_status(
        self, smoothed_score: float, error_rate_pct: float, p95_latency: float, target_sla: float
    ) -> Tuple[ServiceHealthStatus, List[str]]:
        violations = []
        if smoothed_score >= 85.0 and error_rate_pct <= 1.0 and p95_latency <= target_sla:
            return ServiceHealthStatus.HEALTHY, violations

        if smoothed_score >= 50.0 and error_rate_pct <= 10.0 and p95_latency <= 1.8 * target_sla:
            violations.append("SERVICE_DEGRADED")
            return ServiceHealthStatus.DEGRADED, violations

        violations.append("SERVICE_CRITICAL")
        return ServiceHealthStatus.CRITICAL, violations

    def _build_unknown_context(
        self, flow_context: BusinessFlowContext, evaluated_at: datetime, reason: str
    ) -> ServiceHealthContext:
        return ServiceHealthContext(
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            health_status=ServiceHealthStatus.UNKNOWN,
            health_score=50.0,
            raw_health_score=50.0,
            sla_status=SLABudgetStatus.WARNING,
            latency_current_ms=0.0,
            latency_p95_ms=0.0,
            error_rate_pct=0.0,
            throughput_rpm=0.0,
            score_trend=ScoreTrend.STABLE,
            score_delta_5m=0.0,
            active_violations=[reason],
            node_criticality=flow_context.node_criticality,
            evaluated_at=evaluated_at,
        )
