"""Telemetry Job Watchdog & Reaper Service for Sprint F5.11.2."""

import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from sqlalchemy.orm import Session

from app.models.telemetry_job import TelemetryJobRecord

logger = logging.getLogger(__name__)


class TelemetryJobWatchdog:
    """Detects and recovers orphaned closed-loop telemetry jobs whose worker heartbeats expired (>600s)."""

    def __init__(self, heartbeat_timeout_seconds: float = 600.0):
        self.heartbeat_timeout_seconds = heartbeat_timeout_seconds

    def reap_stuck_processing_jobs(self, db: Session) -> int:
        """Find and recover stuck PROCESSING jobs whose last heartbeat is older than timeout."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.heartbeat_timeout_seconds)
        
        try:
            # Query stuck jobs with row-level lease locking, skipping locked rows of active workers
            query = (
                db.query(TelemetryJobRecord)
                .filter(
                    TelemetryJobRecord.status == "PROCESSING",
                    TelemetryJobRecord.last_heartbeat <= cutoff,
                )
                .with_for_update(skip_locked=True)
            )
            stuck_jobs: List[TelemetryJobRecord] = query.all()
            if not stuck_jobs:
                return 0

            reaped_count = 0
            for job in stuck_jobs:
                job.retry_count += 1
                job.last_heartbeat = datetime.now(timezone.utc)
                job.updated_at = datetime.now(timezone.utc)

                if job.retry_count >= job.max_retries:
                    job.status = "FAILED"
                    job.last_error = (
                        f"Job processing failed after exceeding max_retries ({job.max_retries}) "
                        f"due to heartbeat timeout (> {self.heartbeat_timeout_seconds}s)."
                    )
                else:
                    job.status = "RETRYING"
                    job.last_error = (
                        f"Job processing lease expired after {self.heartbeat_timeout_seconds}s heartbeat timeout. "
                        f"Reaped to RETRYING (attempt {job.retry_count}/{job.max_retries})."
                    )
                reaped_count += 1

            db.commit()
            logger.info(f"TelemetryJobWatchdog reaped {reaped_count} stuck PROCESSING telemetry jobs.")
            return reaped_count
        except Exception as e:
            db.rollback()
            logger.error(f"Error in TelemetryJobWatchdog execution: {str(e)}", exc_info=True)
            return 0


def get_job_watchdog() -> TelemetryJobWatchdog:
    return TelemetryJobWatchdog()
