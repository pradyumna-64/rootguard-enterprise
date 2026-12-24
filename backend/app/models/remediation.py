"""Remediation Execution Record Database Model (Sprint F5.12)."""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, FrozenSet, List, Optional
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class RemediationExecutionStatus(str, Enum):
    """Execution lifecycle statuses for RemediationExecutionRecord.

    Canonical pipeline:
        PENDING (or legacy QUEUED) -> EXECUTING -> VERIFYING -> SUCCESS

    Alternative terminal outcomes from VERIFYING:
        - FAILED_ROLLBACK (with health_verification_status=FAILED): sufficient fresh
          post-remediation telemetry confirms continued degradation.
        - FAILED (with health_verification_status=UNVERIFIED): verification deadline
          expired without sufficient fresh evidence, or pre-verification execution failed.

    Terminal states:
        - SUCCESS is strictly terminal (no transitions out).
        - FAILED and FAILED_ROLLBACK are terminal unless explicitly reset to PENDING
          by an authorized operator retry.
    """

    PENDING = "PENDING"
    QUEUED = "QUEUED"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    FAILED_ROLLBACK = "FAILED_ROLLBACK"


class HealthVerificationStatus(str, Enum):
    """Post-remediation health verification outcome contract.

    - PENDING: verification is in progress within the active observation window.
    - PASSED: sufficient fresh post-remediation evidence confirms recovery.
    - FAILED: sufficient fresh post-remediation evidence confirms degradation.
    - UNVERIFIED: verification deadline expired without sufficient fresh evidence.
    """

    PENDING = "PENDING"
    PASSED = "PASSED"
    FAILED = "FAILED"
    UNVERIFIED = "UNVERIFIED"


TERMINAL_REMEDIATION_STATUSES: FrozenSet[str] = frozenset(
    {
        RemediationExecutionStatus.SUCCESS.value,
        RemediationExecutionStatus.FAILED.value,
        RemediationExecutionStatus.FAILED_ROLLBACK.value,
    }
)

ALLOWED_REMEDIATION_STATE_TRANSITIONS: Dict[str, FrozenSet[str]] = {
    RemediationExecutionStatus.PENDING.value: frozenset(
        {
            RemediationExecutionStatus.EXECUTING.value,
            RemediationExecutionStatus.FAILED.value,
        }
    ),
    RemediationExecutionStatus.QUEUED.value: frozenset(
        {
            RemediationExecutionStatus.EXECUTING.value,
            RemediationExecutionStatus.FAILED.value,
        }
    ),
    RemediationExecutionStatus.EXECUTING.value: frozenset(
        {
            RemediationExecutionStatus.VERIFYING.value,
            RemediationExecutionStatus.FAILED.value,
        }
    ),
    RemediationExecutionStatus.VERIFYING.value: frozenset(
        {
            RemediationExecutionStatus.SUCCESS.value,
            RemediationExecutionStatus.FAILED_ROLLBACK.value,
            RemediationExecutionStatus.FAILED.value,
        }
    ),
    RemediationExecutionStatus.SUCCESS.value: frozenset(),
    RemediationExecutionStatus.FAILED.value: frozenset(
        {RemediationExecutionStatus.PENDING.value}
    ),
    RemediationExecutionStatus.FAILED_ROLLBACK.value: frozenset(
        {RemediationExecutionStatus.PENDING.value}
    ),
}


def is_valid_remediation_transition(current_status: str, next_status: str) -> bool:
    """Return True if transitioning from current_status to next_status satisfies the state contract."""
    allowed = ALLOWED_REMEDIATION_STATE_TRANSITIONS.get(current_status)
    if allowed is None:
        return False
    return next_status in allowed


class RemediationExecutionRecord(Base):
    """SQLAlchemy model representing a simulated remediation execution lifecycle record."""

    __tablename__ = "remediation_execution_records"

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"REM-EXEC-{uuid.uuid4().hex[:8].upper()}",
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    remediation_plan_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    governance_request_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="PENDING",
        index=True,
    )
    current_step: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    total_steps: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )
    step_details: Mapped[Optional[Any]] = mapped_column(
        JSON,
        nullable=True,
    )
    execution_logs: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    health_verification_status: Mapped[Optional[str]] = mapped_column(
        String(32),
        nullable=True,
    )
    health_score_post: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )
    verification_started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    verification_deadline_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_heartbeat: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    max_retries: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
