"""Repository abstractions for Project Management & Business Flow models."""

from typing import List, Optional
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.project_management import (
    BusinessFlow,
    Environment,
    Project,
    Service,
    ServiceConnection,
)


class ProjectRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, project_id: UUID) -> Optional[Project]:
        stmt = select(Project).where(Project.id == project_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_organization(self, organization_id: UUID) -> List[Project]:
        stmt = select(Project).where(Project.organization_id == organization_id)
        return list(self.db.execute(stmt).scalars().all())

    def create(self, project: Project) -> Project:
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def update(self, project: Project) -> Project:
        self.db.commit()
        self.db.refresh(project)
        return project

    def delete(self, project: Project) -> None:
        self.db.delete(project)
        self.db.commit()


class EnvironmentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, env_id: UUID) -> Optional[Environment]:
        stmt = select(Environment).where(Environment.id == env_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_project(self, project_id: UUID) -> List[Environment]:
        stmt = select(Environment).where(Environment.project_id == project_id)
        return list(self.db.execute(stmt).scalars().all())

    def create(self, environment: Environment) -> Environment:
        self.db.add(environment)
        self.db.commit()
        self.db.refresh(environment)
        return environment

    def update(self, environment: Environment) -> Environment:
        self.db.commit()
        self.db.refresh(environment)
        return environment

    def delete(self, environment: Environment) -> None:
        self.db.delete(environment)
        self.db.commit()


class ServiceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, service_id: UUID) -> Optional[Service]:
        stmt = select(Service).where(Service.id == service_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_environment(self, environment_id: UUID) -> List[Service]:
        stmt = select(Service).where(Service.environment_id == environment_id)
        return list(self.db.execute(stmt).scalars().all())

    def create(self, service: Service) -> Service:
        self.db.add(service)
        self.db.commit()
        self.db.refresh(service)
        return service

    def update(self, service: Service) -> Service:
        self.db.commit()
        self.db.refresh(service)
        return service

    def delete(self, service: Service) -> None:
        self.db.delete(service)
        self.db.commit()


class BusinessFlowRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, flow_id: UUID) -> Optional[BusinessFlow]:
        stmt = (
            select(BusinessFlow)
            .options(joinedload(BusinessFlow.connections))
            .where(BusinessFlow.id == flow_id)
        )
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_environment(self, environment_id: UUID) -> List[BusinessFlow]:
        stmt = select(BusinessFlow).where(BusinessFlow.environment_id == environment_id)
        return list(self.db.execute(stmt).scalars().all())

    def create(self, flow: BusinessFlow) -> BusinessFlow:
        self.db.add(flow)
        self.db.commit()
        self.db.refresh(flow)
        return flow

    def update(self, flow: BusinessFlow) -> BusinessFlow:
        self.db.commit()
        self.db.refresh(flow)
        return flow

    def update_graph(self, flow: BusinessFlow, graph_json: dict) -> BusinessFlow:
        flow.graph_layout_json = graph_json
        self.db.commit()
        self.db.refresh(flow)
        return flow

    def delete(self, flow: BusinessFlow) -> None:
        self.db.delete(flow)
        self.db.commit()


class ServiceConnectionRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, connection: ServiceConnection) -> ServiceConnection:
        self.db.add(connection)
        self.db.commit()
        self.db.refresh(connection)
        return connection

    def list_by_flow(self, business_flow_id: UUID) -> List[ServiceConnection]:
        stmt = select(ServiceConnection).where(
            ServiceConnection.business_flow_id == business_flow_id
        )
        return list(self.db.execute(stmt).scalars().all())

    def delete(self, connection: ServiceConnection) -> None:
        self.db.delete(connection)
        self.db.commit()
