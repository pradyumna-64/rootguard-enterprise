"""Repository abstractions for Telemetry Module entities."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.telemetry import DeadLetterTelemetry, TelemetryEvent, TelemetrySource


class TelemetrySourceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, source_id: UUID) -> Optional[TelemetrySource]:
        stmt = select(TelemetrySource).where(TelemetrySource.id == source_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_id_and_org(
        self, source_id: UUID, organization_id: UUID
    ) -> Optional[TelemetrySource]:
        stmt = select(TelemetrySource).where(
            TelemetrySource.id == source_id,
            TelemetrySource.organization_id == organization_id,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_org(
        self, organization_id: UUID, limit: int = 100
    ) -> List[TelemetrySource]:
        stmt = (
            select(TelemetrySource)
            .where(TelemetrySource.organization_id == organization_id)
            .order_by(TelemetrySource.created_at.desc())
            .limit(limit)
        )
        return list(self.db.execute(stmt).scalars().all())

    def list_by_orgs(
        self, organization_ids: List[UUID], limit: int = 100
    ) -> List[TelemetrySource]:
        stmt = (
            select(TelemetrySource)
            .where(TelemetrySource.organization_id.in_(organization_ids))
            .order_by(TelemetrySource.created_at.desc())
            .limit(limit)
        )
        return list(self.db.execute(stmt).scalars().all())

    def create(self, source: TelemetrySource) -> TelemetrySource:
        self.db.add(source)
        self.db.commit()
        self.db.refresh(source)
        return source

    def update(
        self, source_id: UUID, update_data: Dict[str, Any]
    ) -> Optional[TelemetrySource]:
        source = self.get_by_id(source_id)
        if not source:
            return None
        for key, value in update_data.items():
            if hasattr(source, key) and value is not None:
                setattr(source, key, value)
        self.db.commit()
        self.db.refresh(source)
        return source

    def delete(self, source_id: UUID) -> bool:
        source = self.get_by_id(source_id)
        if not source:
            return False
        self.db.delete(source)
        self.db.commit()
        return True

    def update_in_org(
        self, source_id: UUID, organization_id: UUID, update_data: Dict[str, Any]
    ) -> Optional[TelemetrySource]:
        source = self.get_by_id_and_org(source_id, organization_id)
        if not source:
            return None
        for key, value in update_data.items():
            if hasattr(source, key) and value is not None and key != "organization_id":
                setattr(source, key, value)
        self.db.commit()
        self.db.refresh(source)
        return source

    def delete_in_org(self, source_id: UUID, organization_id: UUID) -> bool:
        source = self.get_by_id_and_org(source_id, organization_id)
        if not source:
            return False
        self.db.delete(source)
        self.db.commit()
        return True


class TelemetryEventRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, event_id: UUID) -> Optional[TelemetryEvent]:
        stmt = select(TelemetryEvent).where(TelemetryEvent.id == event_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_id_and_org(
        self, event_id: UUID, organization_id: UUID
    ) -> Optional[TelemetryEvent]:
        stmt = select(TelemetryEvent).where(
            TelemetryEvent.id == event_id,
            TelemetryEvent.organization_id == organization_id,
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def list_events(
        self,
        organization_id: UUID,
        source_id: Optional[UUID] = None,
        event_type: Optional[str] = None,
        service_id: Optional[UUID] = None,
        business_flow_id: Optional[UUID] = None,
        limit: int = 100,
    ) -> List[TelemetryEvent]:
        stmt = select(TelemetryEvent).where(
            TelemetryEvent.organization_id == organization_id
        )

        if source_id:
            stmt = stmt.where(TelemetryEvent.source_id == source_id)
        if event_type:
            stmt = stmt.where(TelemetryEvent.event_type == event_type)
        if service_id:
            stmt = stmt.where(TelemetryEvent.service_id == service_id)
        if business_flow_id:
            stmt = stmt.where(TelemetryEvent.business_flow_id == business_flow_id)

        stmt = stmt.order_by(TelemetryEvent.timestamp.desc()).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def check_duplicate(
        self,
        organization_id: UUID,
        trace_id: Optional[str],
        span_id: Optional[str],
        service_id: Optional[UUID],
        metric_name: Optional[str],
        timestamp: datetime,
    ) -> bool:
        """Check if an identical event signature exists within a 5-second window."""
        if trace_id and span_id:
            stmt = select(TelemetryEvent.id).where(
                TelemetryEvent.organization_id == organization_id,
                TelemetryEvent.trace_id == trace_id,
                TelemetryEvent.span_id == span_id,
            )
            return self.db.execute(stmt).first() is not None

        if service_id and metric_name:
            stmt = select(TelemetryEvent.id).where(
                TelemetryEvent.organization_id == organization_id,
                TelemetryEvent.service_id == service_id,
                TelemetryEvent.metric_name == metric_name,
                TelemetryEvent.timestamp == timestamp,
            )
            return self.db.execute(stmt).first() is not None

        return False

    def create(self, event: TelemetryEvent) -> TelemetryEvent:
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)
        return event

    def count_by_org(self, organization_id: UUID) -> int:
        stmt = select(func.count(TelemetryEvent.id)).where(
            TelemetryEvent.organization_id == organization_id
        )
        return self.db.execute(stmt).scalar() or 0


class DeadLetterRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, record: DeadLetterTelemetry) -> DeadLetterTelemetry:
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def list_by_org(
        self, organization_id: UUID, limit: int = 100
    ) -> List[DeadLetterTelemetry]:
        stmt = (
            select(DeadLetterTelemetry)
            .where(DeadLetterTelemetry.organization_id == organization_id)
            .order_by(DeadLetterTelemetry.created_at.desc())
            .limit(limit)
        )
        return list(self.db.execute(stmt).scalars().all())

    def count_by_org(self, organization_id: UUID) -> int:
        stmt = select(func.count(DeadLetterTelemetry.id)).where(
            DeadLetterTelemetry.organization_id == organization_id
        )
        return self.db.execute(stmt).scalar() or 0

    def breakdown_by_rule(self, organization_id: UUID) -> Dict[str, int]:
        stmt = (
            select(
                DeadLetterTelemetry.validation_rule_code,
                func.count(DeadLetterTelemetry.id),
            )
            .where(DeadLetterTelemetry.organization_id == organization_id)
            .group_by(DeadLetterTelemetry.validation_rule_code)
        )
        results = self.db.execute(stmt).all()
        return {code: count for code, count in results}
