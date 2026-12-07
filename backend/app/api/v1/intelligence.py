"""API Router for Unified Enterprise Reliability Control Plane & Intelligence Correlation Engine (Sprint F5.15)."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, has_demo_viewer_restriction
from app.models.identity import User
from app.schemas.intelligence import (
    BlastRadiusEvaluationResponse,
    CrossDomainCorrelationResponse,
    ReliabilityScoreOverviewResponse,
)
from app.services.intelligence_correlation_service import IntelligenceCorrelationService

router = APIRouter(tags=["Enterprise Reliability Control Plane"])


@router.get(
    "/intelligence/overview",
    response_model=ReliabilityScoreOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Tenant Reliability Control Plane Overview",
)
def get_intelligence_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReliabilityScoreOverviewResponse:
    """Retrieve composite tenant reliability health score overview and operational status counts."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    primary_org_id = current_user.memberships[0].organization_id
    if has_demo_viewer_restriction(current_user, db):
        return IntelligenceCorrelationService.get_composite_reliability_overview_readonly(
            db=db,
            organization_id=primary_org_id,
        )

    snapshot = IntelligenceCorrelationService.calculate_composite_reliability_score(
        db=db, organization_id=primary_org_id
    )

    return ReliabilityScoreOverviewResponse(
        organization_id=str(snapshot.organization_id),
        composite_score=snapshot.composite_score,
        healthy_slo_count=snapshot.healthy_slo_count,
        at_risk_slo_count=snapshot.at_risk_slo_count,
        breaching_slo_count=snapshot.breaching_slo_count,
        exhausted_slo_count=snapshot.exhausted_slo_count,
        active_incident_count=snapshot.active_incident_count,
        pending_governance_count=snapshot.pending_governance_count,
        active_guardrail_count=snapshot.active_guardrail_count,
        evaluated_at=snapshot.evaluated_at.isoformat() if snapshot.evaluated_at else "",
    )


@router.get(
    "/intelligence/correlations",
    response_model=List[CrossDomainCorrelationResponse],
    status_code=status.HTTP_200_OK,
    summary="List Cross-Domain Entity Correlations",
)
def list_correlations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[CrossDomainCorrelationResponse]:
    """Retrieve cross-domain entity correlation links connecting SLO breaches, incidents, and guardrails."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    primary_org_id = current_user.memberships[0].organization_id
    if has_demo_viewer_restriction(current_user, db):
        corrs = IntelligenceCorrelationService.list_persisted_correlations(
            db=db, organization_id=primary_org_id
        )
    else:
        corrs = IntelligenceCorrelationService.detect_cross_domain_correlations(
            db=db, organization_id=primary_org_id
        )

    return [
        CrossDomainCorrelationResponse(
            id=c.id,
            organization_id=str(c.organization_id),
            slo_id=c.slo_id,
            incident_id=c.incident_id,
            guardrail_id=c.guardrail_id,
            correlation_type=c.correlation_type,
            confidence_score=c.confidence_score,
            created_at=c.created_at.isoformat() if c.created_at else "",
        )
        for c in corrs
    ]


@router.get(
    "/intelligence/blast-radius",
    response_model=BlastRadiusEvaluationResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate Topology Blast Radius",
)
def evaluate_blast_radius(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BlastRadiusEvaluationResponse:
    """Perform a cycle-safe topology traversal calculating downstream dependency blast radius for active incidents."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    primary_org_id = current_user.memberships[0].organization_id
    return IntelligenceCorrelationService.evaluate_blast_radius(
        db=db, organization_id=primary_org_id
    )
