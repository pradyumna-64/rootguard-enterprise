"""Users API Endpoints Router."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.repositories.identity import UserRepository
from app.schemas.identity import UserProfileOut

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserProfileOut)
def get_current_user_profile(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> UserProfileOut:
    """Retrieve full profile, organization memberships, and role assignments for the current authenticated user."""
    user_repo = UserRepository(db)
    full_user = user_repo.get_by_id(current_user.id)
    if not full_user:
        return current_user
    return full_user
