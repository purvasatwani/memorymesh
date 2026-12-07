"""Shared helpers: org settings, audit log, per-org cache invalidation."""
from __future__ import annotations
import copy
from sqlalchemy.orm import Session
from ..database import utcnow
from ..models import AuditLog, Organization

DEFAULT_SETTINGS: dict = {
    "trust_threshold": 0.70,            # sources below this need review for sensitive attributes
    "replace_margin": 0.15,             # explicit update may replace if reliability >= existing - margin
    "strong_source_gap": 0.20,          # un-flagged contradiction replaces only if candidate is this much more reliable
    "reject_below": 0.40,               # weak sources under this may be rejected when contradicting a strong memory
    "reject_gap": 0.40,
    "min_extraction_confidence": 0.40,
    "low_confidence_threshold": 60,
    "sensitive_attributes": ["holder", "approver", "salary", "security_clearance"],
    "high_impact_values": ["discontinued", "cancelled", "terminated", "decommissioned", "retired", "shut down"],
    "impact_review_min_severity": "medium",
    "source_reliability": {"verified_admin": 0.95, "uploaded_document": 0.70, "imported_csv": 0.65,
                           "user_input": 0.60, "system_inference": 0.35},
    "unknown_author_penalty": 0.25,
    "known_role_bonus": 0.05,
    "confidence_weights": {"source": 0.35, "evidence": 0.25, "recency": 0.10, "corroboration": 0.15, "completeness": 0.15},
    "lifecycle": {"time_sensitive_ttl_days": 90, "recency_half_life_days": {"permanent_until_updated": 730, "time_sensitive": 90,
                                                                           "temporary": 30, "event_based": 365}},
    "retention": {"rejected_days": 90, "audit": "metadata_only"},
}

_cache_versions: dict[int, int] = {}


def cache_version(org_id: int) -> int:
    return _cache_versions.get(org_id, 0)


def bump_cache(org_id: int) -> None:
    """Invalidate derived caches (graph snapshots) for an org. Called on every committed write."""
    _cache_versions[org_id] = _cache_versions.get(org_id, 0) + 1


def merged(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = merged(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def org_settings(db: Session, org_id: int) -> dict:
    org = db.get(Organization, org_id)
    return merged(DEFAULT_SETTINGS, org.settings if org else {})


def audit(db: Session, org_id: int, user_id: int | None, action: str, object_type: str = "", object_id: int | None = None,
          details: dict | None = None) -> None:
    db.add(AuditLog(org_id=org_id, user_id=user_id, action=action, object_type=object_type, object_id=object_id,
                    details=details or {}, created_at=utcnow()))
