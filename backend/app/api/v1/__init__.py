"""API v1 Router Aggregator."""

from fastapi import APIRouter

from app.api.v1.ai import router as ai_router
from app.api.v1.api_keys import router as api_keys_router
from app.api.v1.auth import router as auth_router
from app.api.v1.business_flows import router as business_flows_router
from app.api.v1.environments import router as environments_router
from app.api.v1.events import router as events_router
from app.api.v1.governance import router as governance_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.organizations import router as org_router
from app.api.v1.post_mortem import router as post_mortem_router
from app.api.v1.projects import router as projects_router
from app.api.v1.remediation import router as remediation_router
from app.api.v1.service_connections import router as service_connections_router
from app.api.v1.services import router as services_router
from app.api.v1.telemetry import router as telemetry_router
from app.api.v1.intelligence import router as intelligence_router
from app.api.v1.demo import router as demo_router
from app.api.v1.slo import router as slo_router
from app.api.v1.topology import router as topology_router
from app.api.v1.users import router as users_router
from app.api.v1.webhook import router as webhook_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(api_keys_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(org_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(environments_router)
api_v1_router.include_router(business_flows_router)
api_v1_router.include_router(services_router)
api_v1_router.include_router(service_connections_router)
api_v1_router.include_router(telemetry_router)
api_v1_router.include_router(webhook_router)
api_v1_router.include_router(incidents_router)
api_v1_router.include_router(ai_router)
api_v1_router.include_router(topology_router)
api_v1_router.include_router(governance_router)
api_v1_router.include_router(remediation_router)
api_v1_router.include_router(post_mortem_router)
api_v1_router.include_router(slo_router)
api_v1_router.include_router(intelligence_router)
api_v1_router.include_router(events_router)
api_v1_router.include_router(demo_router)

