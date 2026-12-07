"""Service Health Engine Service for Sprint 4.2.2.

Evaluates service health, tracks SLA budgets, computes sliding window P95 latency and error rates,
applies EMA score smoothing, detects active violations, and emits immutable ServiceHealthContext DTOs.
"""

import math
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories.project_management import ServiceRepository
from app.schemas.telemetry import (
    BusinessFlowContext,
    ScoreTrend,
    ServiceHealthContext,
    ServiceHealthStatus,
    SLABudgetStatus,
)

try:
    import redis as sync_redis
except ImportError:
    sync_redis = None


def _compute_window_metrics(
    samples: List[Tuple[float, bool]], window_seconds: int
) -> Tuple[float, float, float, int]:
    """Compute (p95_latency_ms, error_rate_pct, throughput_rpm, total_samples) from sample list."""
    if not samples:
        return 0.0, 0.0, 0.0, 0

    latencies = [s[0] for s in samples]
    errors = sum(1 for s in samples if s[1])
    total = len(samples)

    latencies.sort()
    p95_idx = int(math.ceil(0.95 * total)) - 1
    p95_idx = max(0, min(p95_idx, total - 1))
    p95_latency = latencies[p95_idx]

    error_rate_pct = (errors / total) * 100.0
    throughput_rpm = (total / float(window_seconds)) * 60.0
    return p95_latency, error_rate_pct, throughput_rpm, total


class SlidingWindowAccumulator:
    """Thread-safe process-local time-bucketed sliding window accumulator for service telemetry metrics.

    NOTE: State is process-local and resets on process restart. For multi-process deployments,
    enable ENABLE_SHARED_HEALTH_ACCUMULATOR=True with Redis or run a single worker process.
    """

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

    def sample_count(self) -> int:
        with self.lock:
            return len(self.samples)

    def is_stale(self, current_epoch: float) -> bool:
        with self.lock:
            if self.last_seen_epoch is None:
                return True
            return (current_epoch - self.last_seen_epoch) > self.timeout_seconds

    def get_metrics(self, current_epoch: float) -> Tuple[float, float, float, int]:
        """Returns (p95_latency_ms, error_rate_pct, throughput_rpm, total_samples)."""
        with self.lock:
            self._evict_expired(current_epoch)
            return _compute_window_metrics(
                [(s[1], s[2]) for s in self.samples], self.window_seconds
            )

    def update_ema(
        self, alpha: float, raw_score: float, evaluated_at: datetime
    ) -> Tuple[float, float]:
        """Atomically update EMA state and return (smoothed_score, prev_score)."""
        with self.lock:
            if self.previous_smoothed_score is None:
                smoothed_score = raw_score
            else:
                smoothed_score = (alpha * raw_score) + ((1.0 - alpha) * self.previous_smoothed_score)

            prev_score = self.previous_smoothed_score or smoothed_score
            self.previous_smoothed_score = smoothed_score
            self.previous_evaluated_at = evaluated_at
            return smoothed_score, prev_score


_ADD_SAMPLE_LUA = """
local window_key = KEYS[1]
local meta_key = KEYS[2]
local ts = tonumber(ARGV[1])
local member = ARGV[2]
local cutoff = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])

redis.call('ZADD', window_key, ts, member)
redis.call('ZREMRANGEBYSCORE', window_key, '-inf', '(' .. tostring(cutoff))
redis.call('EXPIRE', window_key, ttl)

local prev_last = redis.call('HGET', meta_key, 'last_seen_epoch')
if (not prev_last) or (ts > tonumber(prev_last)) then
    redis.call('HSET', meta_key, 'last_seen_epoch', string.format('%.15g', ts))
end
redis.call('EXPIRE', meta_key, ttl)
return 1
"""

_GET_METRICS_LUA = """
local window_key = KEYS[1]
local cutoff = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', window_key, '-inf', '(' .. tostring(cutoff))
return redis.call('ZRANGE', window_key, 0, -1)
"""

_UPDATE_EMA_LUA = """
local meta_key = KEYS[1]
local alpha = tonumber(ARGV[1])
local raw_score = tonumber(ARGV[2])
local eval_at = ARGV[3]
local ttl = tonumber(ARGV[4])

local raw_prev = redis.call('HGET', meta_key, 'previous_smoothed_score')
local smoothed
local prev_out
if not raw_prev then
    smoothed = raw_score
    prev_out = smoothed
else
    local prev_num = tonumber(raw_prev)
    smoothed = (alpha * raw_score) + ((1.0 - alpha) * prev_num)
    prev_out = prev_num
end

redis.call(
    'HSET',
    meta_key,
    'previous_smoothed_score', string.format('%.15g', smoothed),
    'previous_evaluated_at', eval_at
)
redis.call('EXPIRE', meta_key, ttl)
return {string.format('%.15g', smoothed), string.format('%.15g', prev_out)}
"""


class RedisSlidingWindowAccumulator:
    """Redis-backed sliding window and EMA accumulator shared across API and worker processes.

    Uses atomic server-side Redis Lua scripts for window sample insertion/pruning and EMA
    read-modify-write updates with key TTLs. Single-worker deployment remains recommended
    for strict cross-step ordering of (add_sample -> get_metrics -> update_ema) under bursts.
    """

    def __init__(
        self,
        redis_client: Any,
        service_id: UUID,
        window_seconds: int = 60,
        timeout_seconds: int = 180,
        key_prefix: str = "rootguard:health",
    ):
        self.redis = redis_client
        self.service_id = service_id
        self.window_seconds = window_seconds
        self.timeout_seconds = timeout_seconds
        self.window_key = f"{key_prefix}:window:{service_id}"
        self.meta_key = f"{key_prefix}:meta:{service_id}"
        self.ttl_seconds = max(window_seconds, timeout_seconds) * 3

    def add_sample(self, timestamp_epoch: float, latency_ms: float, is_error: bool) -> None:
        member = f"{timestamp_epoch}:{uuid.uuid4().hex}:{float(latency_ms)}:{1 if is_error else 0}"
        cutoff = float(timestamp_epoch) - self.window_seconds
        self.redis.eval(
            _ADD_SAMPLE_LUA,
            2,
            self.window_key,
            self.meta_key,
            repr(float(timestamp_epoch)),
            member,
            repr(cutoff),
            str(self.ttl_seconds),
        )

    def sample_count(self) -> int:
        return int(self.redis.zcard(self.window_key))

    def is_stale(self, current_epoch: float) -> bool:
        raw_last = self.redis.hget(self.meta_key, "last_seen_epoch")
        if raw_last is None:
            return True
        return (current_epoch - float(raw_last)) > self.timeout_seconds

    def get_metrics(self, current_epoch: float) -> Tuple[float, float, float, int]:
        cutoff = float(current_epoch) - self.window_seconds
        members = self.redis.eval(
            _GET_METRICS_LUA,
            1,
            self.window_key,
            repr(cutoff),
        )
        parsed: List[Tuple[float, bool]] = []
        for raw in members:
            val = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            parts = val.rsplit(":", 2)
            if len(parts) == 3:
                parsed.append((float(parts[1]), parts[2] == "1"))
        return _compute_window_metrics(parsed, self.window_seconds)

    def update_ema(
        self, alpha: float, raw_score: float, evaluated_at: datetime
    ) -> Tuple[float, float]:
        res = self.redis.eval(
            _UPDATE_EMA_LUA,
            1,
            self.meta_key,
            repr(float(alpha)),
            repr(float(raw_score)),
            evaluated_at.isoformat(),
            str(self.ttl_seconds),
        )
        smoothed_raw = res[0].decode("utf-8") if isinstance(res[0], bytes) else str(res[0])
        prev_raw = res[1].decode("utf-8") if isinstance(res[1], bytes) else str(res[1])
        return float(smoothed_raw), float(prev_raw)


class ServiceHealthEngineService:
    """Core Service Health Engine evaluating real-time service operational state."""

    # Thread-safe process-local accumulators per service (used when shared Redis accumulator is disabled)
    _accumulators: Dict[UUID, SlidingWindowAccumulator] = {}
    _acc_lock = threading.RLock()
    _shared_redis_client: Optional[Any] = None

    DEFAULT_SLA_LATENCY_MS: float = 250.0
    EMA_ALPHA: float = 0.3  # Smoothing factor

    # Continuous piecewise-linear latency penalty parameters (ratio = (L_p95 - SLA) / SLA)
    LATENCY_WARNING_RATIO: float = 0.5  # 1.5 * target_sla
    LATENCY_WARNING_SLOPE: float = 15.0
    LATENCY_WARNING_BOUNDARY_PENALTY: float = LATENCY_WARNING_SLOPE * LATENCY_WARNING_RATIO  # 7.5
    LATENCY_VIOLATED_SLOPE: float = 35.0
    LATENCY_MAX_PENALTY: float = 50.0

    # Continuous piecewise-linear error-rate penalty parameters (error_rate_pct in [0.0, 100.0])
    ERROR_COMPLIANT_MAX_PCT: float = 1.0
    ERROR_ELEVATED_MAX_PCT: float = 5.0
    ERROR_ELEVATED_SLOPE: float = 7.5
    ERROR_ELEVATED_BOUNDARY_PENALTY: float = (
        ERROR_ELEVATED_SLOPE * (ERROR_ELEVATED_MAX_PCT - ERROR_COMPLIANT_MAX_PCT)  # 30.0
    )
    ERROR_HIGH_SLOPE: float = 1.5
    ERROR_MAX_PENALTY: float = 60.0

    def __init__(self, db: Session):
        self.db = db
        self.service_repo = ServiceRepository(db)

    @classmethod
    def _get_shared_redis_client(cls) -> Optional[Any]:
        if not getattr(settings, "ENABLE_SHARED_HEALTH_ACCUMULATOR", False):
            return None
        if cls._shared_redis_client is not None:
            return cls._shared_redis_client
        if sync_redis is None:
            raise RuntimeError(
                "Shared health accumulator enabled, but redis client library is not installed."
            )
        client = sync_redis.Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=float(getattr(settings, "REDIS_CONNECT_TIMEOUT_SECONDS", 2.0)),
            socket_timeout=float(getattr(settings, "REDIS_SOCKET_TIMEOUT_SECONDS", 5.0)),
        )
        client.ping()
        cls._shared_redis_client = client
        return cls._shared_redis_client

    @classmethod
    def get_accumulator(
        cls, service_id: UUID, window_seconds: int = 60, timeout_seconds: int = 180
    ) -> SlidingWindowAccumulator | RedisSlidingWindowAccumulator:
        redis_client = cls._get_shared_redis_client()
        if redis_client is not None:
            return RedisSlidingWindowAccumulator(
                redis_client=redis_client,
                service_id=service_id,
                window_seconds=window_seconds,
                timeout_seconds=timeout_seconds,
            )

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
        if getattr(settings, "ENABLE_SHARED_HEALTH_ACCUMULATOR", False) and cls._shared_redis_client is not None:
            try:
                cursor = 0
                while True:
                    cursor, keys = cls._shared_redis_client.scan(
                        cursor=cursor, match="rootguard:health:*", count=200
                    )
                    if keys:
                        cls._shared_redis_client.delete(*keys)
                    if cursor == 0 or cursor == b"0":
                        break
            except Exception:
                pass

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
        if acc.is_stale(now_epoch) and acc.sample_count() == 0:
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
        smoothed_score, prev_score = acc.update_ema(self.EMA_ALPHA, raw_score, now_dt)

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
        """Evaluate continuous, monotonically non-decreasing latency penalty in [0.0, 50.0].

        Transition points in excess ratio r = (p95_latency - target_sla) / target_sla:
        - r <= 0.0 (p95_latency <= target_sla): 0.0 (COMPLIANT)
        - 0.0 < r <= 0.5 (target_sla < p95_latency <= 1.5 * target_sla): 15.0 * r in (0.0, 7.5] (WARNING)
        - r > 0.5 (p95_latency > 1.5 * target_sla): min(50.0, 7.5 + 35.0 * (r - 0.5)) in (7.5, 50.0] (VIOLATED)
        """
        violations = []
        safe_sla = target_sla if target_sla > 0.0 else self.DEFAULT_SLA_LATENCY_MS
        if p95_latency <= safe_sla:
            return 0.0, SLABudgetStatus.COMPLIANT, violations

        ratio = (p95_latency - safe_sla) / safe_sla

        if ratio <= self.LATENCY_WARNING_RATIO:
            penalty = self.LATENCY_WARNING_SLOPE * ratio
            status = SLABudgetStatus.WARNING
            violations.append("LATENCY_SLA_WARNING")
        else:
            penalty = min(
                self.LATENCY_MAX_PENALTY,
                self.LATENCY_WARNING_BOUNDARY_PENALTY
                + self.LATENCY_VIOLATED_SLOPE * (ratio - self.LATENCY_WARNING_RATIO),
            )
            status = SLABudgetStatus.VIOLATED
            violations.append("LATENCY_SLA_VIOLATED")

        return penalty, status, violations

    def _eval_error_penalty(self, error_rate_pct: float) -> Tuple[float, List[str]]:
        """Evaluate continuous, monotonically non-decreasing error-rate penalty in [0.0, 60.0].

        Transition points for clamped error rate E = clamp(error_rate_pct, 0.0, 100.0):
        - E <= 1.0%: 0.0
        - 1.0% < E <= 5.0%: 7.5 * (E - 1.0) in (0.0, 30.0] (ELEVATED_ERROR_RATE)
        - E > 5.0%: min(60.0, 30.0 + 1.5 * (E - 5.0)) in (30.0, 60.0] (HIGH_ERROR_RATE)
        """
        violations = []
        clamped_err = max(0.0, min(100.0, float(error_rate_pct)))
        if clamped_err <= self.ERROR_COMPLIANT_MAX_PCT:
            return 0.0, violations

        if clamped_err <= self.ERROR_ELEVATED_MAX_PCT:
            penalty = self.ERROR_ELEVATED_SLOPE * (clamped_err - self.ERROR_COMPLIANT_MAX_PCT)
            violations.append("ELEVATED_ERROR_RATE")
        else:
            penalty = min(
                self.ERROR_MAX_PENALTY,
                self.ERROR_ELEVATED_BOUNDARY_PENALTY
                + self.ERROR_HIGH_SLOPE * (clamped_err - self.ERROR_ELEVATED_MAX_PCT),
            )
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
