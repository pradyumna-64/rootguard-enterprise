"""Authentication API Endpoints Router."""

from collections import OrderedDict, deque
import math
import threading
import time
from typing import Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.models.identity import User
from app.schemas.identity import RefreshTokenRequest, Token, UserCreate, UserLogin, UserOut
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


class BoundedLoginRateLimiter:
    """Thread-safe bounded sliding-window rate limiter using a monotonic clock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()

    def check_and_record(
        self,
        client_key: str,
        *,
        max_attempts: int,
        window_seconds: int,
        max_buckets: int,
    ) -> Optional[int]:
        """Record an attempt and return Retry-After seconds if rate-limited, else None."""
        now = time.monotonic()
        cutoff = now - float(max(1, window_seconds))
        cap_attempts = max(1, int(max_attempts))
        cap_buckets = max(1, int(max_buckets))

        with self._lock:
            bucket = self._buckets.get(client_key)
            if bucket is None:
                while len(self._buckets) >= cap_buckets:
                    self._buckets.popitem(last=False)
                bucket = deque()
                self._buckets[client_key] = bucket
            else:
                self._buckets.move_to_end(client_key)

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= cap_attempts:
                retry_after = max(1, math.ceil(float(window_seconds) - (now - bucket[0])))
                return retry_after

            bucket.append(now)
            return None


_login_rate_limiter = BoundedLoginRateLimiter()


def _resolve_login_client_identity(request: Request, cfg=settings) -> Optional[str]:
    """Resolve safe per-client identity for login rate limiting.

    - Direct TCP peers (no X-Forwarded-For): use peer client_host.
    - Explicit trusted reverse proxy (TRUST_X_FORWARDED_PROTO=True and peer in FORWARDED_ALLOW_IPS):
      extract rightmost untrusted hop from X-Forwarded-For.
    - Untrusted proxy sending X-Forwarded-For: return None to avoid trusting spoofable headers
      and avoid locking out all visitors sharing an untrusted edge proxy IP.
    """
    client_host = getattr(getattr(request, "client", None), "host", None)
    if not client_host:
        return None

    forwarded_for = (request.headers.get("x-forwarded-for") or "").strip()
    if not forwarded_for:
        return client_host

    if not bool(getattr(cfg, "TRUST_X_FORWARDED_PROTO", False)):
        return None

    raw_allowed = getattr(cfg, "FORWARDED_ALLOW_IPS", "127.0.0.1") or ""
    allowed_set = {
        entry.strip() for entry in raw_allowed.split(",") if entry.strip() and entry.strip() != "*"
    }
    if client_host not in allowed_set:
        return None

    hops = [h.strip() for h in forwarded_for.split(",") if h.strip()]
    for hop in reversed(hops):
        if hop not in allowed_set:
            return hop
    return hops[0] if hops else client_host


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_user(
    user_in: UserCreate, db: Session = Depends(get_db)
) -> UserOut:
    """Register a new user account when public registration is enabled."""
    if not bool(getattr(settings, "ALLOW_PUBLIC_REGISTRATION", False)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled in this environment.",
        )
    auth_service = AuthService(db)
    user = auth_service.register_user(user_in)
    return user


@router.post("/login", response_model=Token)
async def login_user(
    request: Request,
    db: Session = Depends(get_db),
) -> Token:
    """Authenticate user credentials (supports both JSON and OAuth2 Form Data for Swagger UI)."""
    if bool(getattr(settings, "ENABLE_LOGIN_RATE_LIMIT", False)):
        client_key = _resolve_login_client_identity(request, settings)
        if client_key is not None:
            retry_after = _login_rate_limiter.check_and_record(
                client_key,
                max_attempts=int(getattr(settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 10)),
                window_seconds=int(getattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 60)),
                max_buckets=int(getattr(settings, "LOGIN_RATE_LIMIT_MAX_BUCKETS", 4096)),
            )
            if retry_after is not None:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many login attempts. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )

    auth_service = AuthService(db)
    content_type = request.headers.get("content-type", "").lower()

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        email = str(form.get("username", ""))
        password = str(form.get("password", ""))
    else:
        try:
            body = await request.json()
            email = str(body.get("email", body.get("username", "")))
            password = str(body.get("password", ""))
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid login payload. Send JSON or Form data.",
            )

    if not email or not password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Both email/username and password are required.",
        )

    credentials = UserLogin(email=email, password=password)
    _, token = auth_service.authenticate_user(credentials)
    return token


@router.post("/refresh", response_model=Token)
def refresh_token(
    refresh_in: RefreshTokenRequest, db: Session = Depends(get_db)
) -> Token:
    """Exchange a valid refresh token for a new access + refresh token pair."""
    auth_service = AuthService(db)
    return auth_service.refresh_access_token(refresh_in.refresh_token)


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    refresh_in: Optional[RefreshTokenRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    """Revoke user session and refresh token."""
    auth_service = AuthService(db)
    refresh_str = refresh_in.refresh_token if refresh_in else None
    auth_service.logout(refresh_token_str=refresh_str, user_id=current_user.id)
    return {"message": "Successfully logged out."}
