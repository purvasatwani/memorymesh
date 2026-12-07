"""Adaptive memory lifecycle + intelligent forgetting.

Classes: permanent_until_updated | temporary | event_based | time_sensitive | historical | expired | pending_verification
Rules are configurable and explicit-validity-first. Facts are NEVER silently expired because they are old:
stale time-sensitive facts are flagged validity_uncertain, only an explicit valid_to expires a memory."""
from __future__ import annotations
from datetime import datetime, timedelta
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from ..models import (AuditLog, Conflict, Decision, Memory, MemoryDependency, MemorySource, MemoryVersion, Relationship, Source,
                      VerificationRequest)
from .common import audit, bump_cache

TIME_SENSITIVE_ATTRS = {"deadline", "status"}


def classify(m: Memory, now: datetime) -> str:
    if m.status == "pending":
        return "pending_verification"
    if m.valid_to is not None and m.valid_to <= now:
        return "expired" if (m.permanence == "temporary" or m.status == "active") and m.superseded_by_id is None else "historical"
    if m.status in ("historical", "corrected"):
        return "historical"
    if m.permanence == "temporary":
        return "temporary"
    if m.event_type:
        return "event_based"
    if m.attribute in TIME_SENSITIVE_ATTRS and m.scope in ("schedule", "delivery", "assigned module", None, "lifecycle"):
        return "time_sensitive"
    return "permanent_until_updated"


def run_lifecycle(db: Session, org_id: int, cfg: dict, now: datetime, user_id: int | None = None) -> dict:
    """Idempotent pass: refresh classes, expire explicit-valid_to memories, flag stale time-sensitive ones."""
    ttl = timedelta(days=cfg["lifecycle"]["time_sensitive_ttl_days"])
    summary = {"reclassified": 0, "expired": 0, "flagged_uncertain": 0, "archived": 0, "purged_rejected": 0}
    for m in db.scalars(select(Memory).where(Memory.org_id == org_id, Memory.status.in_(("active", "historical", "pending", "corrected")))).all():
        if m.status == "active" and m.valid_to is not None and m.valid_to <= now:
            m.status = "historical"
            summary["expired"] += 1
        new = classify(m, now)
        if new != m.lifecycle:
            m.lifecycle = new
            summary["reclassified"] += 1
        stale = m.status == "active" and new == "time_sensitive" and m.valid_to is None and (now - (m.valid_from or m.observed_at or m.recorded_at)) > ttl
        if stale != m.validity_uncertain:
            m.validity_uncertain = stale
            summary["flagged_uncertain"] += 1 if stale else 0
    arch_days = cfg["lifecycle"].get("archive_after_days")
    if arch_days:
        cutoff = now - timedelta(days=arch_days)
        for m in db.scalars(select(Memory).where(Memory.org_id == org_id, Memory.status == "historical", Memory.valid_to < cutoff)).all():
            archive_memory(db, m, now)
            summary["archived"] += 1
    rej_days = cfg["retention"]["rejected_days"]
    for m in db.scalars(select(Memory).where(Memory.org_id == org_id, Memory.status == "rejected", Memory.recorded_at < now - timedelta(days=rej_days))).all():
        delete_memory(db, m, cfg, now, user_id, reason="retention: rejected memory past retention window")
        summary["purged_rejected"] += 1
    audit(db, org_id, user_id, "lifecycle.run", details=summary)
    bump_cache(org_id)
    return summary


def archive_memory(db: Session, m: Memory, now: datetime) -> None:
    m.archived_at, m.status = now, "archived"
    m.lifecycle = "historical"


def delete_memory(db: Session, m: Memory, cfg: dict, now: datetime, user_id: int | None, reason: str = "administrative deletion") -> None:
    """Consistent hard delete: relationships (graph edges), versions, dependencies, corroborations, conflicts, verification
    requests and decision text are removed or redacted. Embeddings are computed on demand (none persisted) and the graph is
    rebuilt from the DB, so no stale index remains; caches are invalidated. Only audit metadata allowed by the
    retention policy is preserved."""
    mid, org = m.id, m.org_id
    meta = {"memory_id": mid, "reason": reason, "retention": cfg["retention"]["audit"]}
    if cfg["retention"]["audit"] == "full":
        meta.update({"attribute": m.attribute, "entity_id": m.entity_id})
    source_id = m.source_id
    db.execute(delete(Relationship).where(Relationship.memory_id == mid))
    db.execute(delete(MemoryDependency).where(MemoryDependency.memory_id == mid))
    db.execute(delete(MemorySource).where(MemorySource.memory_id == mid))
    db.execute(delete(MemoryVersion).where(MemoryVersion.memory_id == mid))
    conflict_ids = [c for c in db.scalars(select(Conflict.id).where((Conflict.memory_a_id == mid) | (Conflict.memory_b_id == mid))).all()]
    if conflict_ids:
        db.execute(delete(VerificationRequest).where(VerificationRequest.conflict_id.in_(conflict_ids)))
        db.execute(delete(Conflict).where(Conflict.id.in_(conflict_ids)))
    db.execute(delete(VerificationRequest).where(VerificationRequest.memory_id == mid))
    db.execute(update(Decision).where(Decision.memory_id == mid).values(memory_id=None, statement="[redacted: memory deleted]", explanation="[redacted: memory deleted]", factors={}))
    db.execute(update(Memory).where(Memory.supersedes_id == mid).values(supersedes_id=None))
    db.execute(update(Memory).where(Memory.superseded_by_id == mid).values(superseded_by_id=None))
    db.delete(m)
    db.flush()
    still_used = db.scalar(select(Memory.id).where(Memory.source_id == source_id).limit(1)) or db.scalar(select(MemorySource.id).where(MemorySource.source_id == source_id).limit(1))
    if not still_used:
        src = db.get(Source, source_id)
        if src:
            src.excerpt, src.content_hash = "[deleted]", None
    audit(db, org, user_id, "memory.delete", "memory", None, meta)
    bump_cache(org)
