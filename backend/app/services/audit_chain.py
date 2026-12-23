"""Audit Chain Service (Sprint F5.12.1).

Manages per-tenant monotonic sequence allocation, canonical HMAC-SHA256 signature generation,
database transaction serialization, and chain verification.
"""

import uuid
from datetime import datetime, timezone
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import is_production_like_environment, settings, validate_secret_strength
from app.core.security import generate_audit_hmac, verify_audit_log_hmac
from app.models.governance import GovernanceAuditLog
from app.models.identity import Organization
from app.schemas.governance import (
    AuditChainVerificationResponse,
    AuditLogVerificationDetail,
    AuditVerificationStatus,
)


def format_canonical_timestamp(ts: datetime | str) -> str:
    if isinstance(ts, str):
        try:
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            return ts
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        else:
            ts = ts.astimezone(timezone.utc)
        return ts.isoformat()
    return str(ts)


class AuditChainService:
    """Service encapsulating cryptographic audit log creation and tenant chain verification."""

    @staticmethod
    def create_audit_entry(
        db: Session,
        organization_id: uuid.UUID,
        event_type: str,
        description: str,
        actor: str = "RootGuard Policy Engine",
        incident_id: Optional[str] = None,
    ) -> GovernanceAuditLog:
        """Create a cryptographically signed audit log entry using per-tenant transaction serialization."""
        # 1. Lock target organization row to serialize per-tenant chain writes
        org = (
            db.query(Organization)
            .filter(Organization.id == organization_id)
            .with_for_update()
            .first()
        )
        if not org:
            # Fall back to locking any existing audit entry for tenant if org row not found
            db.query(GovernanceAuditLog).filter(
                GovernanceAuditLog.organization_id == organization_id
            ).with_for_update().first()

        # 2. Query latest non-legacy cryptographic audit log for tenant
        latest_record = (
            db.query(GovernanceAuditLog)
            .filter(
                GovernanceAuditLog.organization_id == organization_id,
                GovernanceAuditLog.is_legacy == False,
            )
            .order_by(GovernanceAuditLog.chain_sequence.desc())
            .first()
        )

        # 3. Calculate chain sequence & previous signature
        if latest_record and latest_record.chain_sequence is not None:
            chain_sequence = latest_record.chain_sequence + 1
            previous_hmac_signature = latest_record.hmac_signature
        else:
            # Chain root for post-F5.12.1 cryptographic records
            chain_sequence = 1
            previous_hmac_signature = None

        # 4. Generate metadata
        audit_id = f"AUD-LOG-{uuid.uuid4().hex[:6].upper()}"
        timestamp_dt = datetime.now(timezone.utc)
        timestamp_str = format_canonical_timestamp(timestamp_dt)

        # 5. Resolve signing secret (fail closed in production/staging; never auto-generate or rotate)
        secret_key = settings.GOVERNANCE_HMAC_SECRET
        if is_production_like_environment(settings.ENVIRONMENT):
            try:
                secret_key = validate_secret_strength(secret_key, "GOVERNANCE_HMAC_SECRET")
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
        elif not secret_key:
            secret_key = "dev-secret-key-rootguard-enterprise-2026"

        # 6. Generate cryptographic HMAC signature over canonical payload
        hmac_sig = generate_audit_hmac(
            secret_key=secret_key,
            audit_id=audit_id,
            organization_id=str(organization_id),
            chain_sequence=chain_sequence,
            event_type=event_type,
            incident_id=incident_id,
            actor=actor,
            description=description,
            timestamp_str=timestamp_str,
            previous_hmac_signature=previous_hmac_signature,
        )

        # 7. Construct & persist DB record
        audit_entry = GovernanceAuditLog(
            id=audit_id,
            organization_id=organization_id,
            event_type=event_type,
            incident_id=incident_id,
            actor=actor,
            description=description,
            hmac_signature=hmac_sig,
            previous_hmac_signature=previous_hmac_signature,
            is_legacy=False,
            chain_sequence=chain_sequence,
            timestamp=timestamp_dt,
        )
        db.add(audit_entry)
        db.commit()
        db.refresh(audit_entry)
        return audit_entry

    @staticmethod
    def verify_organization_chain(
        db: Session,
        organization_id: uuid.UUID,
        secret_key: Optional[str] = None,
    ) -> AuditChainVerificationResponse:
        """Verify the integrity of an organization's audit log chain."""
        if secret_key is not None:
            resolved_secret = secret_key
        elif is_production_like_environment(settings.ENVIRONMENT):
            try:
                resolved_secret = validate_secret_strength(
                    settings.GOVERNANCE_HMAC_SECRET, "GOVERNANCE_HMAC_SECRET"
                )
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
        else:
            resolved_secret = (
                settings.GOVERNANCE_HMAC_SECRET
                or "dev-secret-key-rootguard-enterprise-2026"
            )

        # Fetch all audit logs for organization
        all_logs = (
            db.query(GovernanceAuditLog)
            .filter(GovernanceAuditLog.organization_id == organization_id)
            .order_by(
                GovernanceAuditLog.is_legacy.desc(),
                GovernanceAuditLog.chain_sequence.asc(),
                GovernanceAuditLog.timestamp.asc(),
            )
            .all()
        )

        details: List[AuditLogVerificationDetail] = []
        corrupted_ids: List[str] = []
        legacy_count = 0
        verified_count = 0
        chain_valid = True
        overall_status = AuditVerificationStatus.VALID

        crypto_records = [log for log in all_logs if not log.is_legacy]
        legacy_records = [log for log in all_logs if log.is_legacy]

        for log in legacy_records:
            legacy_count += 1
            details.append(
                AuditLogVerificationDetail(
                    audit_id=log.id,
                    chain_sequence=log.chain_sequence,
                    status=AuditVerificationStatus.LEGACY_UNVERIFIED,
                    is_legacy=True,
                    detail="Historical pre-F5.12.1 record preserved without cryptographic re-signing.",
                )
            )

        # Map signatures to records for fast lookup across tenant
        sig_map = {
            r.hmac_signature: r
            for r in db.query(GovernanceAuditLog).all()
        }

        prev_record: Optional[GovernanceAuditLog] = None

        for idx, log in enumerate(crypto_records):
            timestamp_str = format_canonical_timestamp(log.timestamp)

            record_status = AuditVerificationStatus.VALID
            detail_msg = "Cryptographic signature and chain linkage verified."

            # 1. Tenant Check
            if str(log.organization_id) != str(organization_id):
                record_status = AuditVerificationStatus.CROSS_TENANT_REFERENCE
                detail_msg = f"Record belongs to organization {log.organization_id}, expected {organization_id}."

            # 2. Signature Check
            elif not verify_audit_log_hmac(
                secret_key=resolved_secret,
                audit_id=log.id,
                organization_id=str(log.organization_id),
                chain_sequence=log.chain_sequence,
                event_type=log.event_type,
                incident_id=log.incident_id,
                actor=log.actor,
                description=log.description,
                timestamp_str=timestamp_str,
                previous_hmac_signature=log.previous_hmac_signature,
                expected_hmac_signature=log.hmac_signature,
            ):
                record_status = AuditVerificationStatus.INVALID_SIGNATURE
                detail_msg = "HMAC signature mismatch over canonical payload."

            # 3. Chain Root Check (First record)
            elif idx == 0:
                if log.chain_sequence != 1:
                    record_status = AuditVerificationStatus.ORDER_VIOLATION
                    detail_msg = f"Chain root sequence is {log.chain_sequence}, expected 1."
                elif log.previous_hmac_signature is not None:
                    record_status = AuditVerificationStatus.ROOT_INVALID
                    detail_msg = f"Chain root previous_hmac_signature must be NULL, got '{log.previous_hmac_signature}'."

            # 4. Subsequent Records (idx > 0)
            else:
                expected_seq = (prev_record.chain_sequence + 1) if prev_record and prev_record.chain_sequence else 1
                if log.chain_sequence != expected_seq:
                    record_status = AuditVerificationStatus.ORDER_VIOLATION
                    detail_msg = f"Sequence gap detected: record sequence is {log.chain_sequence}, expected {expected_seq}."
                elif not log.previous_hmac_signature:
                    record_status = AuditVerificationStatus.MISSING_PREDECESSOR
                    detail_msg = "Missing previous_hmac_signature pointer."
                elif prev_record and log.previous_hmac_signature != prev_record.hmac_signature:
                    # Check if referenced signature exists in DB under another tenant or missing
                    ref_node = sig_map.get(log.previous_hmac_signature)
                    if not ref_node:
                        record_status = AuditVerificationStatus.MISSING_PREDECESSOR
                        detail_msg = f"Referenced predecessor signature '{log.previous_hmac_signature}' is missing from database."
                    elif str(ref_node.organization_id) != str(organization_id):
                        record_status = AuditVerificationStatus.CROSS_TENANT_REFERENCE
                        detail_msg = f"Referenced predecessor signature belongs to another tenant ({ref_node.organization_id})."
                    else:
                        record_status = AuditVerificationStatus.BROKEN_CHAIN
                        detail_msg = f"Previous signature pointer '{log.previous_hmac_signature}' does not match predecessor signature '{prev_record.hmac_signature}'."

            if record_status == AuditVerificationStatus.VALID:
                verified_count += 1
            else:
                chain_valid = False
                corrupted_ids.append(log.id)
                if overall_status == AuditVerificationStatus.VALID:
                    overall_status = record_status

            details.append(
                AuditLogVerificationDetail(
                    audit_id=log.id,
                    chain_sequence=log.chain_sequence,
                    status=record_status,
                    is_legacy=False,
                    detail=detail_msg,
                )
            )
            prev_record = log

        if not crypto_records and legacy_records:
            overall_status = AuditVerificationStatus.LEGACY_UNVERIFIED

        return AuditChainVerificationResponse(
            organization_id=str(organization_id),
            total_logs_checked=len(all_logs),
            verified_count=verified_count,
            legacy_count=legacy_count,
            chain_valid=chain_valid,
            status=overall_status,
            corrupted_log_ids=corrupted_ids,
            details=details,
        )
