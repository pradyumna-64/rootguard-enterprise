"""API v1 Router Aggregator."""

from fastapi import APIRouter

from app.api.v1.ai import router as ai_router
from app.api.v1.auth import router as auth_router
from app.api.v1.business_flows import router as business_flows_router
from app.api.v1.environments import router as environments_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.organizations import router as org_router
from app.api.v1.projects import router as projects_router
from app.api.v1.service_connections import router as service_connections_router
from app.api.v1.services import router as services_router
from app.api.v1.telemetry import router as telemetry_router
from app.api.v1.users import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(org_router)
api_v1_router.include_router(projects_router)
api_v1_router.include_router(environments_router)
api_v1_router.include_router(business_flows_router)
api_v1_router.include_router(services_router)
api_v1_router.include_router(service_connections_router)
api_v1_router.include_router(telemetry_router)
api_v1_router.include_router(incidents_router)
api_v1_router.include_router(ai_router)
