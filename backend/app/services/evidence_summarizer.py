"""Evidence Summarizer Service (Sprint 4.3.3).

Consumes IncidentEvidence DTO from Evidence Store, verifies SHA-256 evidence integrity,
applies deterministic prioritization algorithms (zero AI), builds a 7-stage chronological timeline
with authoritative timestamps, generates explicit placeholders for missing data, and renders
engineer-readable EvidenceSummary DTOs.
"""

import json
import hashlib
import uuid
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.models.evidence import IncidentEvidence, IncidentSummary
from app.schemas.incident import (
    EvidenceSummary,
    SummaryQuality,
    SummaryStatus,
)


class IntegrityVerificationError(Exception):
    """Raised when evidence SHA-256 checksum fails verification."""
    pass


class EvidenceSummarizerService:
    """Core deterministic summarization engine for Incident Intelligence evidence payloads."""

    def __init__(self, db_session=None):
        self.db_session = db_session

    @staticmethod
    def compute_evidence_hash(evidence: IncidentEvidence) -> str:
        """Recomputes SHA-256 checksum over canonical evidence JSON payload."""
        payload_data = {
            "incident_id": str(evidence.incident_id),
            "metrics": evidence.metrics_snapshot or {},
            "health": evidence.service_health_snapshot or {},
            "impact": evidence.impact_snapshot or {},
            "risk": evidence.business_risk_snapshot or {},
            "topology": evidence.topology_snapshot or {},
        }
        canonical_bytes = json.dumps(payload_data, sort_keys=True).encode("utf-8")
        return hashlib.sha256(canonical_bytes).hexdigest()

    def summarize_evidence(
        self, evidence: IncidentEvidence
    ) -> Tuple[EvidenceSummary, float, int, List[str]]:
        """Main deterministic summarization pipeline.

        Returns:
            Tuple of (EvidenceSummary DTO, generation_time_ms, summary_size_bytes, generation_steps)
        """
        start_time = time.perf_counter()
        steps: List[str] = []

        # Step 1: VERIFY_SHA256_HASH
        steps.append("VERIFY_SHA256_HASH")
        computed_hash = self.compute_evidence_hash(evidence)
        verified_at = datetime.now(timezone.utc)
        verified_ver = getattr(evidence, "evidence_version", 1)

        is_integrity_valid = (computed_hash == evidence.integrity_hash)
        if not is_integrity_valid:
            # Hash verification failure handling
            error_msg = f"Evidence SHA-256 hash mismatch! Stored: {evidence.integrity_hash}, Computed: {computed_hash}"
            summary_dto = EvidenceSummary(
                summary_id=uuid.uuid4(),
                incident_id=evidence.incident_id,
                evidence_id=evidence.evidence_id,
                summary_version=1,
                template_version="1.0",
                executive_summary="[INTEGRITY_FAILED] Evidence integrity validation failed due to checksum mismatch.",
                technical_summary=error_msg,
                timeline_summary=[],
                primary_service="UNKNOWN",
                affected_services=[],
                affected_business_capabilities=[],
                health_summary={},
                impact_summary={},
                business_risk_summary={},
                topology_summary={},
                metrics_summary={},
                logs_summary=[],
                traces_summary=[],
                severity_summary="CRITICAL",
                escalation_summary="UNHANDLED",
                integrity_verified=False,
                evidence_integrity_hash=evidence.integrity_hash,
                hash_verified_at=verified_at,
                verified_version=verified_ver,
                summary_status=SummaryStatus.INTEGRITY_FAILED,
                summary_quality=SummaryQuality.FAILED,
                generated_at=verified_at,
            )
            elapsed_ms = (time.perf_counter() - start_time) * 1000.0
            raise IntegrityVerificationError(error_msg)

        # Step 2: EXTRACT_SNAPSHOTS
        steps.append("EXTRACT_SNAPSHOTS")
        health_snap = evidence.service_health_snapshot or {}
        impact_snap = evidence.impact_snapshot or {}
        risk_snap = evidence.business_risk_snapshot or {}
        topo_snap = evidence.topology_snapshot or {}
        metrics_snap = evidence.metrics_snapshot or {}
        logs_raw = evidence.log_metadata or []
        traces_raw = evidence.trace_metadata or []

        primary_service = (
            health_snap.get("service_name")
            or topo_snap.get("service_name")
            or "Unknown Service"
        )
        affected_services = impact_snap.get("impacted_downstream_service_names", [])
        if primary_service and primary_service not in affected_services:
            affected_services = [primary_service] + affected_services

        affected_capabilities = risk_snap.get("affected_business_capabilities", [])

        # Quality Tracker
        quality_status = SummaryQuality.COMPLETE

        # Step 3: FILTER_TOP_METRICS
        steps.append("FILTER_TOP_METRICS")
        if metrics_snap:
            metrics_summary = {
                "error_rate_pct": metrics_snap.get("error_rate_pct", 0.0),
                "latency_p95_ms": metrics_snap.get("latency_p95_ms", 0.0),
                "latency_current_ms": metrics_snap.get("latency_current_ms", 0.0),
                "throughput_rpm": metrics_snap.get("throughput_rpm", 0.0),
                "sla_status": metrics_snap.get("sla_status", "UNKNOWN"),
            }
        else:
            quality_status = SummaryQuality.PARTIAL
            metrics_summary = {
                "status": "UNAVAILABLE",
                "placeholder": "[METRICS_UNAVAILABLE: No metric samples recorded in evaluation window]"
            }

        # Step 4: FILTER_TOP_LOGS
        steps.append("FILTER_TOP_LOGS")
        if logs_raw:
            # Filter FATAL/ERROR and sort by timestamp desc
            filtered_logs = [
                log for log in logs_raw
                if str(log.get("severity_level", "")).upper() in ["FATAL", "ERROR"]
            ]
            sorted_logs = sorted(
                filtered_logs,
                key=lambda x: str(x.get("timestamp", "")),
                reverse=True
            )
            logs_summary = sorted_logs[:10]
            if not logs_summary:
                logs_summary = logs_raw[:10]
        else:
            logs_summary = [{
                "log_id": "PLACEHOLDER",
                "severity_level": "INFO",
                "message": "[LOGS_UNAVAILABLE: No error logs recorded for incident timeframe]"
            }]

        # Step 5: FILTER_TOP_TRACES
        steps.append("FILTER_TOP_TRACES")
        if traces_raw:
            # Filter status_code >= 500 or duration_ms > 200.0
            filtered_traces = [
                tr for tr in traces_raw
                if tr.get("status_code", 200) >= 500 or tr.get("duration_ms", 0.0) > 200.0
            ]
            sorted_traces = sorted(
                filtered_traces,
                key=lambda x: x.get("duration_ms", 0.0),
                reverse=True
            )
            traces_summary = sorted_traces[:10]
            if not traces_summary:
                traces_summary = traces_raw[:10]
        else:
            traces_summary = [{
                "trace_id": "PLACEHOLDER",
                "duration_ms": 0.0,
                "status_code": 0,
                "operation_name": "[TRACES_UNAVAILABLE: No trace spans captured for incident timeframe]"
            }]

        if not topo_snap:
            quality_status = SummaryQuality.DEGRADED

        # Step 6: BUILD_CHRONOLOGICAL_TIMELINE
        steps.append("BUILD_CHRONOLOGICAL_TIMELINE")
        created_iso = evidence.created_at.isoformat() if hasattr(evidence.created_at, "isoformat") else str(evidence.created_at)
        timeline_summary = [
            {
                "stage": 1,
                "name": "Telemetry Event Capture",
                "timestamp": metrics_snap.get("timestamp", created_iso),
                "authoritative_field": "TelemetryEvent.timestamp",
                "details": f"Raw telemetry ingested for service '{primary_service}'"
            },
            {
                "stage": 2,
                "name": "Business Flow Mapping",
                "timestamp": topo_snap.get("mapped_at", created_iso),
                "authoritative_field": "BusinessFlowContext.mapped_at",
                "details": f"Mapped to flow '{topo_snap.get('business_flow_name', 'Default')}' (version {topo_snap.get('business_flow_version', 1)})"
            },
            {
                "stage": 3,
                "name": "Service Health Evaluation",
                "timestamp": health_snap.get("evaluated_at", created_iso),
                "authoritative_field": "ServiceHealthContext.evaluated_at",
                "details": f"Health status: {health_snap.get('health_status', 'CRITICAL')}, Score: {health_snap.get('health_score', 0.0):.1f}/100.0"
            },
            {
                "stage": 4,
                "name": "Cascading Impact Analysis",
                "timestamp": impact_snap.get("analyzed_at", created_iso),
                "authoritative_field": "ImpactContext.analyzed_at",
                "details": f"Blast radius score: {impact_snap.get('blast_radius_score', 0.0):.1f}/100.0 ({impact_snap.get('blast_radius_scope', 'SYSTEM_WIDE')})"
            },
            {
                "stage": 5,
                "name": "Business Risk Evaluation",
                "timestamp": risk_snap.get("evaluated_at", created_iso),
                "authoritative_field": "BusinessRiskContext.evaluated_at",
                "details": f"Risk level: {risk_snap.get('business_risk_level', 'CRITICAL')}, Score: {risk_snap.get('business_risk_score', 0.0):.1f}/100.0, Priority: {risk_snap.get('business_priority', 'P1')}"
            },
            {
                "stage": 6,
                "name": "Incident Generation",
                "timestamp": created_iso,
                "authoritative_field": "IncidentContext.created_at",
                "details": f"Incident created for service '{primary_service}'"
            },
            {
                "stage": 7,
                "name": "Evidence Store & Verification",
                "timestamp": verified_at.isoformat(),
                "authoritative_field": "hash_verified_at",
                "details": f"Diagnostic evidence collection stored & SHA-256 verified ({evidence.integrity_hash[:12]}...)"
            }
        ]

        # Step 7: RENDER_SUMMARY_TEMPLATES
        steps.append("RENDER_SUMMARY_TEMPLATES")
        severity_val = risk_snap.get("business_risk_level") or impact_snap.get("impact_severity") or health_snap.get("health_status") or "CRITICAL"
        escalation_val = risk_snap.get("recommended_escalation_level", "EXECUTIVE")
        flow_name = topo_snap.get("business_flow_name") or health_snap.get("business_flow_name") or "Core Business Flow"
        risk_score = risk_snap.get("business_risk_score", 100.0)

        exec_summary = (
            f"[{severity_val}] Incident on primary service '{primary_service}' in business flow '{flow_name}'. "
            f"Business Risk Score is {risk_score:.1f}/100.0 ({severity_val} risk level). "
            f"Recommended escalation: {escalation_val}."
        )

        health_status = health_snap.get("health_status", "CRITICAL")
        health_score = health_snap.get("health_score", 0.0)
        current_lat = metrics_snap.get("latency_current_ms", health_snap.get("latency_current_ms", 0.0))
        p95_lat = metrics_snap.get("latency_p95_ms", health_snap.get("latency_p95_ms", 0.0))
        err_rate = metrics_snap.get("error_rate_pct", health_snap.get("error_rate_pct", 100.0))
        sla_stat = health_snap.get("sla_status", "VIOLATED")
        violations = ", ".join(health_snap.get("active_violations", ["SERVICE_DEGRADED"]))

        tech_summary = (
            f"Service '{primary_service}' experienced {health_status} state with health score {health_score:.1f}/100.0. "
            f"Current latency: {current_lat:.1f}ms (P95: {p95_lat:.1f}ms), Error Rate: {err_rate:.1f}%. "
            f"SLA Status: {sla_stat}. Active Violations: {violations}."
        )

        summary_dto = EvidenceSummary(
            summary_id=uuid.uuid4(),
            incident_id=evidence.incident_id,
            evidence_id=evidence.evidence_id,
            summary_version=1,
            template_version="1.0",
            executive_summary=exec_summary,
            technical_summary=tech_summary,
            timeline_summary=timeline_summary,
            primary_service=primary_service,
            affected_services=affected_services,
            affected_business_capabilities=affected_capabilities,
            health_summary=health_snap,
            impact_summary=impact_snap,
            business_risk_summary=risk_snap,
            topology_summary=topo_snap,
            metrics_summary=metrics_summary,
            logs_summary=logs_summary,
            traces_summary=traces_summary,
            severity_summary=severity_val,
            escalation_summary=escalation_val,
            integrity_verified=True,
            evidence_integrity_hash=evidence.integrity_hash,
            hash_verified_at=verified_at,
            verified_version=verified_ver,
            summary_status=SummaryStatus.GENERATED,
            summary_quality=quality_status,
            generated_at=verified_at,
        )

        # Step 8: PERSIST_SUMMARY
        steps.append("PERSIST_SUMMARY")
        if self.db_session:
            summary_model = IncidentSummary(
                summary_id=str(summary_dto.summary_id),
                incident_id=str(summary_dto.incident_id),
                evidence_id=str(summary_dto.evidence_id),
                summary_version=summary_dto.summary_version,
                template_version=summary_dto.template_version,
                executive_summary=summary_dto.executive_summary,
                technical_summary=summary_dto.technical_summary,
                timeline_summary=summary_dto.timeline_summary,
                primary_service=summary_dto.primary_service,
                affected_services=summary_dto.affected_services,
                affected_business_capabilities=summary_dto.affected_business_capabilities,
                health_summary=summary_dto.health_summary,
                impact_summary=summary_dto.impact_summary,
                business_risk_summary=summary_dto.business_risk_summary,
                topology_summary=summary_dto.topology_summary,
                metrics_summary=summary_dto.metrics_summary,
                logs_summary=summary_dto.logs_summary,
                traces_summary=summary_dto.traces_summary,
                severity_summary=summary_dto.severity_summary,
                escalation_summary=summary_dto.escalation_summary,
                integrity_verified=summary_dto.integrity_verified,
                evidence_integrity_hash=summary_dto.evidence_integrity_hash,
                hash_verified_at=summary_dto.hash_verified_at,
                verified_version=summary_dto.verified_version,
                summary_status=summary_dto.summary_status.value,
                summary_quality=summary_dto.summary_quality.value,
                generated_at=summary_dto.generated_at,
            )
            self.db_session.add(summary_model)
            self.db_session.commit()

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        summary_size_bytes = len(json.dumps(summary_dto.model_dump(mode="json")).encode("utf-8"))

        return summary_dto, elapsed_ms, summary_size_bytes, steps
