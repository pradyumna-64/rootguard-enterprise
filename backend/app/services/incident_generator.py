"""Incident Generator Service (Sprint 4.3.1).

Entry point component for Sprint 4.3 Incident Intelligence.
Evaluates BusinessRiskContext, enforces 15-minute sliding window deduplication,
handles incident reopening, executes non-AI deterministic failure correlation,
assigns team ownership, and emits IncidentContext DTOs.
"""

import logging
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas.incident import (
    IncidentContext,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
)
from app.schemas.telemetry import (
    BusinessFlowContext,
    BusinessRiskContext,
    ImpactContext,
    ServiceHealthContext,
)

logger = logging.getLogger(__name__)


# Default static team ownership registry
DEFAULT_OWNERSHIP_MAP: Dict[str, str] = {
    "checkout": "Checkout & Order Management Team",
    "payment": "Payments Platform Team",
    "customer": "Identity & Access Management Team",
    "inventory": "Logistics & Supply Chain Team",
    "notification": "Customer Messaging Team",
    "api gateway": "Core Infrastructure Team",
    "frontend": "Storefront Web Team",
}


class IncidentGeneratorService:
    """Core Incident Generator Service for Incident Intelligence."""

    # Thread-safe sliding window cache for active incidents & correlation tracking
    # _active_incidents: Dict[(env_id, flow_id, service_id), (timestamp_epoch, IncidentContext)]
    _active_incidents: Dict[Tuple[UUID, Optional[UUID], UUID], Tuple[float, IncidentContext]] = {}

    # _correlation_registry: Dict[correlation_key, (timestamp_epoch, IncidentContext)]
    _correlation_registry: Dict[str, Tuple[float, IncidentContext]] = {}

    _cache_lock = threading.RLock()
    DEDUPLICATION_WINDOW_SECONDS: float = 900.0  # 15 minutes

    def __init__(self):
        pass

    @classmethod
    def clear_cache(cls) -> None:
        """Clear active incident cache (used in testing & reset)."""
        with cls._cache_lock:
            cls._active_incidents.clear()
            cls._correlation_registry.clear()

    def generate_incident(
        self,
        db: Session,
        flow_context: BusinessFlowContext,
        health_context: ServiceHealthContext,
        impact_context: ImpactContext,
        risk_context: BusinessRiskContext,
    ) -> Tuple[bool, str, str, Optional[IncidentContext]]:
        """Evaluate BusinessRiskContext and generate or deduplicate IncidentContext DTO."""

        now_dt = datetime.now(timezone.utc)
        now_epoch = time.time()

        # 1. Check if Incident Should be Generated
        if risk_context.business_risk_score == 0.0 or health_context.health_score >= 99.9:
            return False, "HEALTHY_NO_INCIDENT", "NO_INCIDENT_REQUIRED", None

        key = (
            flow_context.organization_id,
            flow_context.environment_id,
            flow_context.business_flow_id,
            flow_context.service_id,
        )

        # 2. Check 15-Minute Sliding Window Deduplication & Reopen Logic
        with self._cache_lock:
            if key in self._active_incidents:
                last_time, existing_ctx = self._active_incidents[key]
                time_elapsed = now_epoch - last_time

                # Active ongoing incident within 15-minute window -> Suppress Duplicate
                if existing_ctx.incident_status in [
                    IncidentStatus.OPEN,
                    IncidentStatus.ACKNOWLEDGED,
                    IncidentStatus.INVESTIGATING,
                ] and time_elapsed <= self.DEDUPLICATION_WINDOW_SECONDS:
                    logger.info(
                        f"Deduplicated duplicate incident for service '{flow_context.service_name}' "
                        f"within {time_elapsed:.1f}s window."
                    )
                    return False, "RISK_THRESHOLD_EXCEEDED", "SUPPRESSED_ACTIVE_INCIDENT_EXISTS", existing_ctx

                # Resolved incident within 15-minute window -> Reopen Existing Incident
                elif existing_ctx.incident_status == IncidentStatus.RESOLVED and time_elapsed <= self.DEDUPLICATION_WINDOW_SECONDS:
                    existing_ctx.incident_status = IncidentStatus.INVESTIGATING
                    existing_ctx.business_risk_score = risk_context.business_risk_score
                    self._active_incidents[key] = (now_epoch, existing_ctx)
                    logger.info(f"Reopened resolved incident '{existing_ctx.incident_id}' due to re-degradation.")
                    return True, "RISK_THRESHOLD_EXCEEDED", "REOPENED_EXISTING_INCIDENT", existing_ctx

        # Check active incident in database if not found in memory cache
        if db is not None:
            try:
                from app.models.incident import IncidentRecord
                active_db_inc = (
                    db.query(IncidentRecord)
                    .filter(
                        IncidentRecord.organization_id == flow_context.organization_id,
                        IncidentRecord.service_id == flow_context.service_id,
                        IncidentRecord.status.in_(["OPEN", "ACKNOWLEDGED", "INVESTIGATING"]),
                    )
                    .order_by(IncidentRecord.created_at.desc(), IncidentRecord.id.desc())
                    .first()
                )
                if active_db_inc:
                    db_created = active_db_inc.created_at
                    if db_created and db_created.tzinfo is None:
                        db_created = db_created.replace(tzinfo=timezone.utc)
                    time_elapsed = max(0.0, (now_dt - db_created).total_seconds()) if db_created else 0.0
                    try:
                        inc_uuid = UUID(active_db_inc.id.replace("INC-", "").split("-")[-1])
                    except Exception:
                        inc_uuid = uuid.uuid4()

                    corr_key = f"{flow_context.environment_id}:{flow_context.business_flow_id}:{flow_context.service_id}"
                    existing_ctx = IncidentContext(
                        incident_id=inc_uuid,
                        organization_id=active_db_inc.organization_id,
                        environment_id=flow_context.environment_id,
                        business_flow_id=flow_context.business_flow_id,
                        business_flow_name=flow_context.business_flow_name,
                        service_id=flow_context.service_id,
                        service_name=active_db_inc.service_name or flow_context.service_name,
                        incident_title=active_db_inc.title,
                        incident_description=active_db_inc.description or "",
                        incident_type=self._determine_incident_type(health_context, impact_context),
                        incident_status=IncidentStatus(active_db_inc.status) if hasattr(IncidentStatus, str(active_db_inc.status)) else IncidentStatus.OPEN,
                        incident_severity=IncidentSeverity(active_db_inc.severity) if hasattr(IncidentSeverity, str(active_db_inc.severity)) else IncidentSeverity.CRITICAL,
                        incident_priority=IncidentPriority.P1,
                        business_risk_score=risk_context.business_risk_score,
                        affected_business_capabilities=list(risk_context.affected_business_capabilities),
                        impacted_services=[flow_context.service_name],
                        recommended_owner="Core Platform Operations Team",
                        correlation_key=corr_key,
                        generated_at=db_created or now_dt,
                        error_rate_provenance=getattr(active_db_inc, "error_rate_provenance", "UNKNOWN") or "UNKNOWN",
                    )
                    with self._cache_lock:
                        self._active_incidents[key] = (now_epoch, existing_ctx)
                        self._correlation_registry[corr_key] = (now_epoch, existing_ctx)
                    logger.info(
                        f"Deduplicated against active database incident '{active_db_inc.id}' "
                        f"for service '{flow_context.service_name}' ({time_elapsed:.1f}s window)."
                    )
                    return False, "RISK_THRESHOLD_EXCEEDED", "SUPPRESSED_ACTIVE_INCIDENT_EXISTS", existing_ctx
            except Exception as db_err:
                logger.warning(f"Database deduplication check note: {db_err}")

        # 3. Determine Severity, Priority & Incident Type
        severity, priority = self._determine_severity_and_priority(
            risk_context.business_risk_score,
            impact_context.entry_point_impacted,
            health_context.health_status,
            health_context.sla_status,
            risk_context.business_risk_level.value if hasattr(risk_context.business_risk_level, "value") else str(risk_context.business_risk_level),
        )

        incident_type = self._determine_incident_type(health_context, impact_context)

        # 4. Resolve Owner Team
        owner, owner_res = self._resolve_owner(flow_context.service_name, impact_context.entry_point_impacted)

        # 5. Deterministic Parent-Child Correlation Strategy
        corr_key = f"{flow_context.environment_id}:{flow_context.business_flow_id}:{flow_context.service_id}"
        parent_id = None

        with self._cache_lock:
            # Check if an upstream entry point or parent service incident exists for this flow
            flow_corr_prefix = f"{flow_context.environment_id}:{flow_context.business_flow_id}:"
            for c_key, (c_time, c_parent_ctx) in self._correlation_registry.items():
                if c_key.startswith(flow_corr_prefix) and c_key != corr_key:
                    if (now_epoch - c_time) <= self.DEDUPLICATION_WINDOW_SECONDS:
                        parent_id = c_parent_ctx.incident_id
                        # Append child service to parent's impacted services list (up to 20)
                        if flow_context.service_name not in c_parent_ctx.impacted_services and len(c_parent_ctx.impacted_services) < 20:
                            c_parent_ctx.impacted_services.append(flow_context.service_name)
                        break

        # 6. Generate Deterministic Title & Description
        primary_capability = (
            risk_context.affected_business_capabilities[0]
            if risk_context.affected_business_capabilities
            else f"{flow_context.service_name} Operations"
        )
        title = f"[{severity.value}] {flow_context.service_name} Service Degradation impacting {primary_capability}"

        caps_str = ", ".join(risk_context.affected_business_capabilities[:3])
        description = (
            f"Service '{flow_context.service_name}' in Business Flow '{flow_context.business_flow_name}' "
            f"experienced {health_context.health_status} status (Health Score: {health_context.health_score:.1f}, "
            f"Business Risk: {risk_context.business_risk_score:.1f}). Impacted Capabilities: {caps_str}."
        )

        # Combine source microservice and downstream cascade names
        impacted_svc_names = [flow_context.service_name]
        for d_name in impact_context.impacted_downstream_service_names:
            if d_name not in impacted_svc_names:
                impacted_svc_names.append(d_name)

        new_incident = IncidentContext(
            incident_id=uuid.uuid4(),
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            incident_title=title,
            incident_description=description,
            incident_type=incident_type,
            incident_status=IncidentStatus.OPEN,
            incident_severity=severity,
            incident_priority=priority,
            incident_source="BUSINESS_RISK_ENGINE",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=impacted_svc_names,
            recommended_owner=owner,
            correlation_key=corr_key,
            parent_incident_id=parent_id,
            generated_at=now_dt,
        )

        # Store in deduplication & correlation registry
        with self._cache_lock:
            self._active_incidents[key] = (now_epoch, new_incident)
            self._correlation_registry[corr_key] = (now_epoch, new_incident)

        return True, "RISK_THRESHOLD_EXCEEDED", "CREATED_NEW_INCIDENT", new_incident

    def _determine_severity_and_priority(
        self,
        risk_score: float,
        entry_impacted: bool,
        health_status: str,
        sla_status: str,
        risk_level: str,
    ) -> Tuple[IncidentSeverity, IncidentPriority]:
        """Determine severity & priority with override rules."""
        if risk_score > 80.0:
            sev, prio = IncidentSeverity.CRITICAL, IncidentPriority.P1
        elif risk_score > 55.0:
            sev, prio = IncidentSeverity.HIGH, IncidentPriority.P2
        elif risk_score > 25.0:
            sev, prio = IncidentSeverity.WARNING, IncidentPriority.P3
        else:
            sev, prio = IncidentSeverity.INFO, IncidentPriority.P4

        # Override 1: Entry Point Disruption + CRITICAL Health -> Floor at CRITICAL / P1
        if entry_impacted and health_status == "CRITICAL":
            sev, prio = IncidentSeverity.CRITICAL, IncidentPriority.P1

        # Override 2: SLA Violated + HIGH Risk Level -> Floor at HIGH / P2
        elif sla_status == "VIOLATED" and risk_level == "HIGH" and sev in [IncidentSeverity.INFO, IncidentSeverity.WARNING]:
            sev, prio = IncidentSeverity.HIGH, IncidentPriority.P2

        return sev, prio

    def _determine_incident_type(
        self, health_context: ServiceHealthContext, impact_context: ImpactContext
    ) -> IncidentType:
        if health_context.error_rate_pct > 20.0:
            return IncidentType.ERROR_RATE
        elif health_context.sla_status == "VIOLATED":
            return IncidentType.LATENCY_SLA
        elif len(impact_context.impacted_downstream_service_ids) > 1:
            return IncidentType.DEPENDENCY_CASCADE
        elif health_context.health_score < 30.0:
            return IncidentType.AVAILABILITY
        return IncidentType.SYSTEM_DEGRADATION

    def _resolve_owner(self, service_name: str, entry_impacted: bool) -> Tuple[str, str]:
        svc_lower = service_name.lower()
        for key, owner_team in DEFAULT_OWNERSHIP_MAP.items():
            if key in svc_lower:
                return owner_team, f"Matched service keyword '{key}' in ownership registry."

        if entry_impacted:
            return "Core Ingress Gateway Team", "Assigned based on entry point disruption status."

        return "Core Platform Operations Team", "Assigned default fallback platform team."
