"""Security utilities for password hashing and JWT token operations."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
import jwt
from passlib.context import CryptContext

from app.core.config import is_production_like_environment, settings, validate_secret_strength

# Using pbkdf2_sha256 as default with bcrypt compatibility for robust cross-platform security
pwd_context = CryptContext(schemes=["pbkdf2_sha256", "bcrypt"], deprecated="auto")


def _get_jwt_signing_key() -> str:
    """Resolve JWT signing key, enforcing strict strength validation in production and staging."""
    if is_production_like_environment(settings.ENVIRONMENT):
        try:
            return validate_secret_strength(settings.SECRET_KEY, "SECRET_KEY")
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
    if not settings.SECRET_KEY or not settings.SECRET_KEY.strip():
        raise RuntimeError("SECRET_KEY is unconfigured.")
    return settings.SECRET_KEY


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a hashed password."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Generate secure password hash."""
    return pwd_context.hash(password)


def create_access_token(
    subject: str | Any, expires_delta: Optional[timedelta] = None
) -> str:
    """Create JWT access token with unique JTI claim."""
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )

    to_encode = {
        "jti": str(uuid.uuid4()),
        "exp": expire,
        "sub": str(subject),
        "type": "access",
    }
    encoded_jwt = jwt.encode(
        to_encode, _get_jwt_signing_key(), algorithm=settings.ALGORITHM
    )
    return encoded_jwt


def create_refresh_token(
    subject: str | Any, expires_delta: Optional[timedelta] = None
) -> tuple[str, datetime]:
    """Create JWT refresh token with unique JTI claim and return tuple of (token_str, expiration_datetime)."""
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        )

    to_encode = {
        "jti": str(uuid.uuid4()),
        "exp": expire,
        "sub": str(subject),
        "type": "refresh",
    }
    encoded_jwt = jwt.encode(
        to_encode, _get_jwt_signing_key(), algorithm=settings.ALGORITHM
    )
    return encoded_jwt, expire


def decode_token(token: str) -> Optional[dict[str, Any]]:
    """Decode and validate a JWT token payload."""
    try:
        payload = jwt.decode(
            token, _get_jwt_signing_key(), algorithms=[settings.ALGORITHM]
        )
        return payload
    except (jwt.PyJWTError, RuntimeError):
        return None


import hashlib
import hmac


def canonicalize_audit_payload(
    audit_id: str,
    organization_id: str,
    chain_sequence: Optional[int],
    event_type: str,
    incident_id: Optional[str],
    actor: str,
    description: str,
    timestamp_str: str,
    previous_hmac_signature: Optional[str],
) -> bytes:
    """Canonicalize audit record fields into deterministic pipe-separated UTF-8 bytes."""
    seq_str = str(chain_sequence) if chain_sequence is not None else ""
    inc_str = incident_id or ""
    prev_sig_str = previous_hmac_signature or ""

    parts = [
        audit_id or "",
        organization_id or "",
        seq_str,
        event_type or "",
        inc_str,
        actor or "",
        description or "",
        timestamp_str or "",
        prev_sig_str,
    ]
    canonical_text = "|".join(parts)
    return canonical_text.encode("utf-8")


def generate_audit_hmac(
    secret_key: str,
    audit_id: str,
    organization_id: str,
    chain_sequence: Optional[int],
    event_type: str,
    incident_id: Optional[str],
    actor: str,
    description: str,
    timestamp_str: str,
    previous_hmac_signature: Optional[str],
) -> str:
    """Generate HMAC-SHA256 signature for canonicalized audit log payload."""
    secret_bytes = secret_key.encode("utf-8")
    payload_bytes = canonicalize_audit_payload(
        audit_id=audit_id,
        organization_id=organization_id,
        chain_sequence=chain_sequence,
        event_type=event_type,
        incident_id=incident_id,
        actor=actor,
        description=description,
        timestamp_str=timestamp_str,
        previous_hmac_signature=previous_hmac_signature,
    )
    return hmac.new(secret_bytes, payload_bytes, hashlib.sha256).hexdigest()


def verify_audit_log_hmac(
    secret_key: str,
    audit_id: str,
    organization_id: str,
    chain_sequence: Optional[int],
    event_type: str,
    incident_id: Optional[str],
    actor: str,
    description: str,
    timestamp_str: str,
    previous_hmac_signature: Optional[str],
    expected_hmac_signature: str,
) -> bool:
    """Verify audit log HMAC signature using constant-time string comparison."""
    if not expected_hmac_signature:
        return False
    calculated = generate_audit_hmac(
        secret_key=secret_key,
        audit_id=audit_id,
        organization_id=organization_id,
        chain_sequence=chain_sequence,
        event_type=event_type,
        incident_id=incident_id,
        actor=actor,
        description=description,
        timestamp_str=timestamp_str,
        previous_hmac_signature=previous_hmac_signature,
    )
    return hmac.compare_digest(calculated, expected_hmac_signature)


# --- API Key Cryptographic Management ---

API_KEY_PREFIX = "rg_live_"


def generate_api_key(custom_prefix: str = API_KEY_PREFIX) -> tuple[str, str, str]:
    """Generate a cryptographically secure API key with prefix.

    Returns:
        tuple[str, str, str]: (full_plaintext_key, key_prefix, key_hash)
    """
    import secrets
    # 32 bytes of urlsafe randomness produces ~43 characters
    random_entropy = secrets.token_urlsafe(32)
    plaintext_key = f"{custom_prefix}{random_entropy}"
    # Prefix includes first 16 characters for visual UI identification
    prefix = plaintext_key[:16]
    key_hash = hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()
    return plaintext_key, prefix, key_hash


def hash_api_key(plaintext_key: str) -> str:
    """Compute SHA-256 hash of an API key for safe database storage and lookup."""
    return hashlib.sha256(plaintext_key.encode("utf-8")).hexdigest()


def verify_api_key_hash(plaintext_key: str, expected_hash: str) -> bool:
    """Verify an API key using constant-time string comparison to prevent timing attacks."""
    if not plaintext_key or not expected_hash:
        return False
    computed_hash = hash_api_key(plaintext_key)
    return hmac.compare_digest(computed_hash, expected_hash)


