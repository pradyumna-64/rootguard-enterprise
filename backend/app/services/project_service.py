"""Project & Environment Service Layer."""

from typing import List, Optional
from uuid import UUID
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project_management import Environment, Project, Service
from app.repositories.identity import AuditLogRepository, OrganizationRepository, UserRepository
from app.repositories.project_management import (
    EnvironmentRepository,
    ProjectRepository,
    ServiceRepository,
)
from app.schemas.project_management import (
    EnvironmentCreate,
    EnvironmentUpdate,
    ProjectCreate,
    ProjectUpdate,
    ServiceCreate,
)


class ProjectService:
    def __init__(self, db: Session):
        self.db = db
        self.org_repo = OrganizationRepository(db)
        self.user_repo = UserRepository(db)
        self.project_repo = ProjectRepository(db)
        self.env_repo = EnvironmentRepository(db)
        self.service_repo = ServiceRepository(db)
        self.audit_repo = AuditLogRepository(db)

    def _is_authorized_for_org(self, organization_id: UUID, user_id: UUID) -> bool:
        member = self.org_repo.get_member(organization_id=organization_id, user_id=user_id)
        if member:
            return True
        user = self.user_repo.get_by_id(user_id)
        return bool(user and user.is_superuser)

    def create_project(self, project_in: ProjectCreate, user_id: UUID) -> Project:
        if not self._is_authorized_for_org(project_in.organization_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to create project in this organization.",
            )

        project = Project(
            organization_id=project_in.organization_id,
            name=project_in.name,
            description=project_in.description,
        )
        created_project = self.project_repo.create(project)

        # Automatically create default 'Development' environment for the project
        dev_env = Environment(
            project_id=created_project.id,
            name="Development",
            environment_type="DEV",
            region="us-east-1",
        )
        self.env_repo.create(dev_env)

        self.audit_repo.log(
            action="PROJECT_CREATED",
            resource_type="Project",
            actor_id=user_id,
            organization_id=project_in.organization_id,
            resource_id=str(created_project.id),
            metadata={"name": created_project.name},
        )

        return created_project

    def get_project_by_id(
        self,
        project_id: UUID,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> Project:
        project = self.project_repo.get_by_id(project_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )
        if organization_id is not None and project.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )
        if not self._is_authorized_for_org(project.organization_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )
        return project

    def update_project(
        self,
        project_id: UUID,
        project_in: ProjectUpdate,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> Project:
        project = self.get_project_by_id(project_id, user_id, organization_id=organization_id)
        if project_in.name is not None:
            project.name = project_in.name
        if project_in.description is not None:
            project.description = project_in.description
        return self.project_repo.update(project)

    def delete_project(
        self,
        project_id: UUID,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> None:
        project = self.get_project_by_id(project_id, user_id, organization_id=organization_id)
        self.project_repo.delete(project)

    def list_organization_projects(
        self, organization_id: UUID, user_id: UUID
    ) -> List[Project]:
        if not self._is_authorized_for_org(organization_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized for this organization.",
            )
        return self.project_repo.list_by_organization(organization_id)

    def create_environment(
        self,
        env_in: EnvironmentCreate,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> Environment:
        project = self.project_repo.get_by_id(env_in.project_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )
        if organization_id is not None and project.organization_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )
        if not self._is_authorized_for_org(project.organization_id, user_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )

        env = Environment(
            project_id=env_in.project_id,
            name=env_in.name,
            environment_type=env_in.environment_type,
            region=env_in.region,
        )
        return self.env_repo.create(env)

    def get_environment_by_id(
        self,
        env_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> Environment:
        env = self.env_repo.get_by_id(env_id)
        if not env:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Environment not found.",
            )

        env_org_id = self.env_repo.get_organization_id_for_environment(env_id)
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

        return env

    def update_environment(
        self,
        env_id: UUID,
        env_in: EnvironmentUpdate,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> Environment:
        env = self.get_environment_by_id(
            env_id, user_id=user_id, organization_id=organization_id
        )
        if env_in.name is not None:
            env.name = env_in.name
        if env_in.environment_type is not None:
            env.environment_type = env_in.environment_type
        if env_in.region is not None:
            env.region = env_in.region
        return self.env_repo.update(env)

    def delete_environment(
        self,
        env_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> None:
        env = self.get_environment_by_id(
            env_id, user_id=user_id, organization_id=organization_id
        )
        self.env_repo.delete(env)

    def list_project_environments(
        self,
        project_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> List[Environment]:
        if user_id is not None or organization_id is not None:
            project = self.project_repo.get_by_id(project_id)
            if not project:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found.",
                )
            if organization_id is not None and project.organization_id != organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found.",
                )
            if user_id is not None and not self._is_authorized_for_org(project.organization_id, user_id):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found.",
                )
        return self.env_repo.list_by_project(project_id)

    def create_service(
        self,
        service_in: ServiceCreate,
        user_id: UUID,
        organization_id: Optional[UUID] = None,
    ) -> Service:
        env = self.get_environment_by_id(
            service_in.environment_id,
            user_id=user_id,
            organization_id=organization_id,
        )

        service = Service(
            environment_id=service_in.environment_id,
            name=service_in.name,
            service_type=service_in.service_type,
            criticality=service_in.criticality or "MEDIUM",
            health_status=service_in.health_status or "UNKNOWN",
            endpoint_url=service_in.endpoint_url,
            metadata_json=service_in.metadata_json or {},
        )
        return self.service_repo.create(service)

    def list_environment_services(
        self,
        environment_id: UUID,
        user_id: Optional[UUID] = None,
        organization_id: Optional[UUID] = None,
    ) -> List[Service]:
        if user_id is not None or organization_id is not None:
            self.get_environment_by_id(
                environment_id,
                user_id=user_id,
                organization_id=organization_id,
            )
        return self.service_repo.list_by_environment(environment_id)
