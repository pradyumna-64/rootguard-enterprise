"""Business Flow Service Layer."""

from typing import Any, Dict, List, Optional
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project_management import BusinessFlow, Service, ServiceConnection
from app.repositories.identity import AuditLogRepository, OrganizationRepository, UserRepository
from app.repositories.project_management import (
    BusinessFlowRepository,
    EnvironmentRepository,
    ServiceConnectionRepository,
    ServiceRepository,
)
from app.schemas.project_management import BusinessFlowCreate, BusinessFlowUpdate, ServiceConnectionCreate


def get_shopflow_template_graph() -> Dict[str, Any]:
    return {
        "nodes": [
            {
                "id": "node-customer",
                "name": "Customer",
                "service_type": "THIRD_PARTY",
                "criticality": "HIGH",
                "health_status": "HEALTHY",
                "endpoint_url": "https://customer.storefront.internal",
                "sla_latency_ms": 100,
                "position": {"x": 100, "y": 150},
            },
            {
                "id": "node-frontend",
                "name": "Frontend",
                "service_type": "MICROSERVICE",
                "criticality": "HIGH",
                "health_status": "HEALTHY",
                "endpoint_url": "http://frontend.web:3000",
                "sla_latency_ms": 200,
                "position": {"x": 350, "y": 150},
            },
            {
                "id": "node-api-gateway",
                "name": "API Gateway",
                "service_type": "API_GATEWAY",
                "criticality": "MISSION_CRITICAL",
                "health_status": "HEALTHY",
                "endpoint_url": "http://api-gateway.corp.internal:8080",
                "sla_latency_ms": 150,
                "position": {"x": 600, "y": 150},
            },
            {
                "id": "node-checkout",
                "name": "Checkout Service",
                "service_type": "MICROSERVICE",
                "criticality": "MISSION_CRITICAL",
                "health_status": "HEALTHY",
                "endpoint_url": "http://checkout-service:8001",
                "sla_latency_ms": 250,
                "position": {"x": 850, "y": 150},
            },
            {
                "id": "node-payment",
                "name": "Payment Service",
                "service_type": "MICROSERVICE",
                "criticality": "MISSION_CRITICAL",
                "health_status": "HEALTHY",
                "endpoint_url": "http://payment-service:8002",
                "sla_latency_ms": 300,
                "position": {"x": 1100, "y": 50},
            },
            {
                "id": "node-inventory",
                "name": "Inventory Service",
                "service_type": "MICROSERVICE",
                "criticality": "HIGH",
                "health_status": "HEALTHY",
                "endpoint_url": "http://inventory-service:8003",
                "sla_latency_ms": 200,
                "position": {"x": 1100, "y": 250},
            },
            {
                "id": "node-notification",
                "name": "Notification Service",
                "service_type": "MICROSERVICE",
                "criticality": "MEDIUM",
                "health_status": "HEALTHY",
                "endpoint_url": "http://notification-service:8004",
                "sla_latency_ms": 500,
                "position": {"x": 1350, "y": 150},
            },
        ],
        "edges": [
            {
                "id": "edge-cust-front",
                "source": "node-customer",
                "target": "node-frontend",
                "label": "HTTPS 100ms",
                "connection_type": "HTTP",
                "max_latency_ms": 100,
            },
            {
                "id": "edge-front-gw",
                "source": "node-frontend",
                "target": "node-api-gateway",
                "label": "HTTP 150ms",
                "connection_type": "HTTP",
                "max_latency_ms": 150,
            },
            {
                "id": "edge-gw-checkout",
                "source": "node-api-gateway",
                "target": "node-checkout",
                "label": "gRPC 200ms",
                "connection_type": "GRPC",
                "max_latency_ms": 200,
            },
            {
                "id": "edge-checkout-payment",
                "source": "node-checkout",
                "target": "node-payment",
                "label": "HTTPS 300ms",
                "connection_type": "HTTP",
                "max_latency_ms": 300,
            },
            {
                "id": "edge-checkout-inventory",
                "source": "node-checkout",
                "target": "node-inventory",
                "label": "HTTP 200ms",
                "connection_type": "HTTP",
                "max_latency_ms": 200,
            },
            {
                "id": "edge-payment-notify",
                "source": "node-payment",
                "target": "node-notification",
                "label": "Async Queue",
                "connection_type": "ASYNC",
                "max_latency_ms": 500,
            },
            {
                "id": "edge-inventory-notify",
                "source": "node-inventory",
                "target": "node-notification",
                "label": "Async Event",
                "connection_type": "ASYNC",
                "max_latency_ms": 500,
            },
        ],
    }


class BusinessFlowService:
    def __init__(self, db: Session):
        self.db = db
        self.org_repo = OrganizationRepository(db)
        self.user_repo = UserRepository(db)
        self.flow_repo = BusinessFlowRepository(db)
        self.env_repo = EnvironmentRepository(db)
        self.service_repo = ServiceRepository(db)
        self.connection_repo = ServiceConnectionRepository(db)
        self.audit_repo = AuditLogRepository(db)

    def _is_authorized_for_org(self, organization_id: UUID, user_id: UUID) -> bool:
        member = self.org_repo.get_member(organization_id=organization_id, user_id=user_id)
        if member:
            return True
        user = self.user_repo.get_by_id(user_id)
        return bool(user and user.is_superuser)

    def _verify_environment_access(
        self,
        environment_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> UUID:
        env = self.env_repo.get_by_id(environment_id)
        if not env:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Environment not found.",
            )

        env_org_id = self.env_repo.get_organization_id_for_environment(environment_id)
        if not env_org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Environment not found.",
            )

        if organization_id is not None and env_org_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Environment not found.",
            )

        if user_id is not None and not self._is_authorized_for_org(env_org_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Environment not found.",
            )

        return env_org_id

    def _sync_graph_nodes_to_services(
        self, environment_id: UUID, graph_layout: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Auto-persist nodes defined in a Business Flow topology into the services database table."""
        if not graph_layout or not isinstance(graph_layout, dict) or not graph_layout.get("nodes"):
            return graph_layout

        existing_services = {
            s.name: s for s in self.service_repo.list_by_environment(environment_id)
        }
        for node in graph_layout["nodes"]:
            node_name = node.get("name")
            if node_name:
                if node_name not in existing_services:
                    svc = Service(
                        environment_id=environment_id,
                        name=node_name,
                        service_type=node.get("service_type", "MICROSERVICE"),
                        criticality=node.get("criticality", "MEDIUM"),
                        health_status=node.get("health_status", "HEALTHY"),
                        endpoint_url=node.get("endpoint_url"),
                    )
                    saved_svc = self.service_repo.create(svc)
                    existing_services[node_name] = saved_svc
                    node["service_id"] = str(saved_svc.id)
                else:
                    node["service_id"] = str(existing_services[node_name].id)

        return graph_layout

    def create_business_flow(
        self,
        flow_in: BusinessFlowCreate,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> BusinessFlow:
        self._verify_environment_access(
            flow_in.environment_id,
            user_id=user_id,
            organization_id=organization_id,
        )

        graph_layout = flow_in.graph_layout_json or {}
        if getattr(flow_in, "template_type", None) == "SHOPFLOW" or (
            isinstance(flow_in.name, str) and "shopflow" in flow_in.name.lower()
        ):
            if not graph_layout or not graph_layout.get("nodes"):
                graph_layout = get_shopflow_template_graph()

        # Auto-persist topology nodes as Services in the database
        graph_layout = self._sync_graph_nodes_to_services(
            flow_in.environment_id, graph_layout
        )

        flow = BusinessFlow(
            environment_id=flow_in.environment_id,
            name=flow_in.name,
            description=flow_in.description,
            sla_max_latency_ms=flow_in.sla_max_latency_ms,
            version=flow_in.version or 1,
            status=flow_in.status or "DRAFT",
            graph_layout_json=graph_layout,
            created_by=user_id,
            updated_by=user_id,
        )
        created_flow = self.flow_repo.create(flow)

        self.audit_repo.log(
            action="BUSINESS_FLOW_CREATED",
            resource_type="BusinessFlow",
            actor_id=user_id,
            resource_id=str(created_flow.id),
            metadata={"name": created_flow.name, "version": created_flow.version},
        )

        return created_flow

    def get_flow_by_id(
        self,
        flow_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> BusinessFlow:
        flow = self.flow_repo.get_by_id(flow_id)
        if not flow:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business Flow not found.",
            )

        flow_org_id = self.flow_repo.get_organization_id_for_business_flow(flow_id)
        if not flow_org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business Flow not found.",
            )

        if organization_id is not None and flow_org_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business Flow not found.",
            )

        if user_id is not None and not self._is_authorized_for_org(flow_org_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Business Flow not found.",
            )

        return flow

    def list_environment_flows(
        self,
        environment_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> List[BusinessFlow]:
        if user_id is not None or organization_id is not None:
            self._verify_environment_access(
                environment_id,
                user_id=user_id,
                organization_id=organization_id,
            )
        return self.flow_repo.list_by_environment(environment_id)

    def update_flow(
        self,
        flow_id: UUID,
        flow_in: BusinessFlowUpdate,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> BusinessFlow:
        flow = self.get_flow_by_id(
            flow_id, user_id=user_id, organization_id=organization_id
        )

        if flow_in.name is not None:
            flow.name = flow_in.name
        if flow_in.description is not None:
            flow.description = flow_in.description
        if flow_in.sla_max_latency_ms is not None:
            flow.sla_max_latency_ms = flow_in.sla_max_latency_ms
        if flow_in.version is not None:
            flow.version = flow_in.version
        else:
            flow.version += 1
        if flow_in.status is not None:
            flow.status = flow_in.status
        if flow_in.is_active is not None:
            flow.is_active = flow_in.is_active
        if flow_in.graph_layout_json is not None:
            flow.graph_layout_json = flow_in.graph_layout_json

        flow.updated_by = user_id

        self.db.commit()
        self.db.refresh(flow)

        self.audit_repo.log(
            action="BUSINESS_FLOW_UPDATED",
            resource_type="BusinessFlow",
            actor_id=user_id,
            resource_id=str(flow.id),
            metadata={"name": flow.name, "version": flow.version, "status": flow.status},
        )

        return flow

    def save_graph_layout(
        self,
        flow_id: UUID,
        graph_data: Dict[str, Any],
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> BusinessFlow:
        flow = self.get_flow_by_id(
            flow_id, user_id=user_id, organization_id=organization_id
        )
        synced_graph = self._sync_graph_nodes_to_services(flow.environment_id, graph_data)
        flow.version += 1
        flow.updated_by = user_id
        return self.flow_repo.update_graph(flow, synced_graph)

    def create_connection(
        self,
        conn_in: ServiceConnectionCreate,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> ServiceConnection:
        flow = self.get_flow_by_id(
            conn_in.business_flow_id,
            user_id=user_id,
            organization_id=organization_id,
        )
        flow_org_id = self.flow_repo.get_organization_id_for_business_flow(flow.id)

        src_svc = self.service_repo.get_by_id(conn_in.source_service_id)
        if not src_svc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Source service not found.",
            )
        src_org_id = self.service_repo.get_organization_id_for_service(conn_in.source_service_id)

        tgt_svc = self.service_repo.get_by_id(conn_in.target_service_id)
        if not tgt_svc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target service not found.",
            )
        tgt_org_id = self.service_repo.get_organization_id_for_service(conn_in.target_service_id)

        if (
            src_svc.environment_id != flow.environment_id
            or tgt_svc.environment_id != flow.environment_id
            or src_org_id != flow_org_id
            or tgt_org_id != flow_org_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Services in connection must belong to the same environment and organization as the business flow.",
            )

        conn = ServiceConnection(
            business_flow_id=conn_in.business_flow_id,
            source_service_id=conn_in.source_service_id,
            target_service_id=conn_in.target_service_id,
            connection_type=conn_in.connection_type,
            max_latency_ms=conn_in.max_latency_ms,
        )
        return self.connection_repo.create(conn)

    def list_flow_connections(
        self,
        business_flow_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> List[ServiceConnection]:
        self.get_flow_by_id(
            business_flow_id,
            user_id=user_id,
            organization_id=organization_id,
        )
        return self.connection_repo.list_by_flow(business_flow_id)

    def delete_flow(
        self,
        flow_id: UUID,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> None:
        flow = self.get_flow_by_id(
            flow_id,
            user_id=user_id,
            organization_id=organization_id,
        )
        self.flow_repo.delete(flow)
