"""Evidence Store Service (Sprint 4.3.2).

Diagnostic evidence preservation engine for Incident Intelligence.
Captures raw snapshots (metrics, traces, logs, health, impact, risk, topology DAG),
computes SHA-256 integrity checksums, and persists immutable IncidentEvidence records into PostgreSQL.
"""

import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.evidence import IncidentEvidence as IncidentEvidenceModel
from app.schemas.incident import (
    CollectionStatus,
    IncidentContext,
    IncidentEvidence as IncidentEvidenceSchema,
)
from app.schemas.telemetry import (
    BusinessFlowContext,
    BusinessRiskContext,
    ImpactContext,
    ServiceHealthContext,
)

logger = logging.getLogger(__name__)


class EvidenceStoreService:
    """Core Service for Evidence Collection & Preservation."""

    MAX_TELEMETRY_EVENTS: int = 500

    def __init__(self):
        pass

    def collect_and_store_evidence(
        self,
        db: Session,
        incident_context: IncidentContext,
        flow_context: BusinessFlowContext,
        health_context: ServiceHealthContext,
        impact_context: ImpactContext,
        risk_context: BusinessRiskContext,
        raw_telemetry_events: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[IncidentEvidenceSchema, CollectionStatus, float, str, Dict[str, int], List[str]]:
        """Collect complete diagnostic evidence and persist immutable IncidentEvidence record."""

        start_time = time.time()
        missing_sources: List[str] = []
        status = CollectionStatus.COMPLETE

        # 1. Telemetry Events Capture (Cap at 500 events)
        events_list = raw_telemetry_events or []
        if len(events_list) > self.MAX_TELEMETRY_EVENTS:
            events_list = events_list[: self.MAX_TELEMETRY_EVENTS]
            status = CollectionStatus.COMPLETE_WITH_WARNINGS

        # 2. Extract Structured Snapshots
        metrics_snapshot = {
            "latency_current_ms": health_context.latency_current_ms,
            "latency_p95_ms": health_context.latency_p95_ms,
            "error_rate_pct": health_context.error_rate_pct,
            "throughput_rpm": health_context.throughput_rpm,
            "sla_status": health_context.sla_status,
        }

        health_snapshot = health_context.model_dump(mode="json")
        impact_snapshot = impact_context.model_dump(mode="json")
        risk_snapshot = risk_context.model_dump(mode="json")

        topology_snapshot = {
            "business_flow_id": str(flow_context.business_flow_id) if flow_context.business_flow_id else None,
            "business_flow_name": flow_context.business_flow_name,
            "business_flow_version": flow_context.business_flow_version,
            "environment_id": str(flow_context.environment_id),
            "service_id": str(flow_context.service_id),
            "service_name": flow_context.service_name,
            "is_entry_point": flow_context.is_entry_point,
            "upstream_node_ids": flow_context.upstream_node_ids,
            "downstream_node_ids": flow_context.downstream_node_ids,
            "node_criticality": flow_context.node_criticality,
        }

        # Extract log & trace metadata from raw_telemetry_events
        trace_metadata = []
        log_metadata = []

        if events_list:
            for ev in events_list:
                payload = ev.get("payload_json") or {}
                if isinstance(payload, str):
                    try:
                        payload = json.loads(payload)
                    except Exception:
                        payload = {}

                t_id = ev.get("trace_id")
                s_id = ev.get("span_id")
                if t_id or s_id:
                    trace_metadata.append({
                        "trace_id": t_id or f"tr-{uuid.uuid4().hex[:16]}",
                        "span_id": s_id or f"sp-{uuid.uuid4().hex[:8]}",
                        "parent_span_id": None,
                        "service_name": payload.get("service_name") or flow_context.service_name,
                        "operation_name": payload.get("endpoint") or f"POST /api/v1/{flow_context.service_name.lower()}",
                        "duration_ms": ev.get("latency_ms") or health_context.latency_current_ms,
                        "status_code": ev.get("status_code") or (500 if health_context.error_rate_pct > 0 else 200),
                        "timestamp": ev.get("timestamp") or datetime.now(timezone.utc).isoformat(),
                    })

                status_code = ev.get("status_code", 200)
                exc_class = payload.get("exception_class")
                err_detail = payload.get("error_detail")
                tx_id = payload.get("customer_checkout_tx_id")
                if status_code >= 400 or exc_class or err_detail or (ev.get("error_count") or 0) > 0:
                    log_msg = err_detail or f"HTTP {status_code} error recorded for service {flow_context.service_name}"
                    if tx_id:
                        log_msg += f" [tx_id: {tx_id}]"
                    log_metadata.append({
                        "log_id": f"log-{str(ev.get('id', uuid.uuid4()))[:12]}",
                        "timestamp": ev.get("timestamp") or datetime.now(timezone.utc).isoformat(),
                        "service_name": payload.get("service_name") or flow_context.service_name,
                        "severity_level": "ERROR" if status_code >= 500 else "WARN",
                        "message": log_msg,
                        "error_code": exc_class or f"HTTP_{status_code}",
                        "stack_trace_snippet": f"{exc_class}: {err_detail}" if exc_class else f"Error count: {ev.get('error_count', 1)}",
                    })

        # 3. Provenance Metadata
        provenance = {
            "collector_component": "EVIDENCE_STORE_SERVICE",
            "collection_timestamp": datetime.now(timezone.utc).isoformat(),
            "source_pipeline": "ROOTGUARD_BFIE_V1",
        }

        # 4. Compute SHA-256 Integrity Checksum Over Canonical JSON Payloads
        payload_data = {
            "incident_id": str(incident_context.incident_id),
            "metrics": metrics_snapshot,
            "health": health_snapshot,
            "impact": impact_snapshot,
            "risk": risk_snapshot,
            "topology": topology_snapshot,
        }
        canonical_bytes = json.dumps(payload_data, sort_keys=True).encode("utf-8")
        integrity_hash = hashlib.sha256(canonical_bytes).hexdigest()

        # Ensure all UUID fields are valid python uuid.UUID instances
        def to_uuid(val: Any) -> Optional[uuid.UUID]:
            if val is None:
                return None
            if isinstance(val, uuid.UUID):
                return val
            try:
                return uuid.UUID(str(val))
            except Exception:
                return uuid.UUID(bytes=hashlib.md5(str(val).encode("utf-8")).digest())

        safe_incident_id = to_uuid(incident_context.incident_id) or uuid.uuid4()
        safe_org_id = to_uuid(flow_context.organization_id) or uuid.uuid4()
        safe_env_id = to_uuid(flow_context.environment_id) or uuid.uuid4()
        safe_flow_id = to_uuid(flow_context.business_flow_id)
        safe_svc_id = to_uuid(flow_context.service_id) or uuid.uuid4()

        # 5. Check Append-Only Versioning
        existing_versions = (
            db.query(IncidentEvidenceModel)
            .filter(IncidentEvidenceModel.incident_id == str(safe_incident_id))
            .order_by(IncidentEvidenceModel.evidence_version.desc())
            .all()
        )

        version = 1
        parent_evidence_id = None
        if existing_versions:
            version = existing_versions[0].evidence_version + 1
            parent_evidence_id = existing_versions[0].evidence_id

        # 6. Build Database Model
        now_dt = datetime.now(timezone.utc)
        evidence_id = uuid.uuid4()

        db_model = IncidentEvidenceModel(
            evidence_id=str(evidence_id),
            incident_id=str(safe_incident_id),
            evidence_version=version,
            parent_evidence_id=str(parent_evidence_id) if parent_evidence_id else None,
            organization_id=str(safe_org_id),
            environment_id=str(safe_env_id),
            business_flow_id=str(safe_flow_id) if safe_flow_id else None,
            service_id=str(safe_svc_id),
            evidence_timestamp=incident_context.generated_at,
            integrity_hash=integrity_hash,
            telemetry_events=events_list,
            trace_metadata=trace_metadata,
            log_metadata=log_metadata,
            metrics_snapshot=metrics_snapshot,
            service_health_snapshot=health_snapshot,
            impact_snapshot=impact_snapshot,
            business_risk_snapshot=risk_snapshot,
            topology_snapshot=topology_snapshot,
            related_services=impact_context.impacted_downstream_service_names,
            related_business_capabilities=list(risk_context.affected_business_capabilities),
            collection_status=status.value if hasattr(status, "value") else str(status),
            provenance=provenance,
            created_at=now_dt,
        )

        db.add(db_model)
        db.commit()
        db.refresh(db_model)

        duration_ms = (time.time() - start_time) * 1000.0

        # Calculate snapshot byte sizes
        snapshot_sizes = {
            "metrics_snapshot_bytes": len(json.dumps(metrics_snapshot)),
            "health_snapshot_bytes": len(json.dumps(health_snapshot)),
            "impact_snapshot_bytes": len(json.dumps(impact_snapshot)),
            "risk_snapshot_bytes": len(json.dumps(risk_snapshot)),
            "topology_snapshot_bytes": len(json.dumps(topology_snapshot)),
            "telemetry_events_bytes": len(json.dumps(events_list)),
        }

        dto = IncidentEvidenceSchema.model_validate(db_model)
        return dto, status, duration_ms, integrity_hash, snapshot_sizes, missing_sources

    def get_evidence_by_incident_id(self, db: Session, incident_id: UUID) -> Optional[IncidentEvidenceSchema]:
        """Retrieve latest IncidentEvidence DTO by incident_id."""
        record = (
            db.query(IncidentEvidenceModel)
            .filter(IncidentEvidenceModel.incident_id == str(incident_id))
            .order_by(IncidentEvidenceModel.evidence_version.desc())
            .first()
        )
        return IncidentEvidenceSchema.model_validate(record) if record else None

    def list_evidence_by_service_id(self, db: Session, service_id: UUID, limit: int = 20) -> List[IncidentEvidenceSchema]:
        """List IncidentEvidence DTOs for a service_id."""
        records = (
            db.query(IncidentEvidenceModel)
            .filter(IncidentEvidenceModel.service_id == str(service_id))
            .order_by(IncidentEvidenceModel.created_at.desc())
            .limit(limit)
            .all()
        )
        return [IncidentEvidenceSchema.model_validate(r) for r in records]
