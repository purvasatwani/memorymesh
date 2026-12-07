"""Relational schema. Bitemporal memory rows: valid time (valid_from/valid_to) + transaction time
(recorded_at/accepted_at/closed_at/superseded_at). History is never destroyed on supersession."""
from datetime import datetime
from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base, utcnow

ROLES = ("admin", "analyst", "viewer")
MEMORY_STATUSES = ("active", "historical", "pending", "rejected", "corrected", "archived")


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email"), CheckConstraint("role in ('admin','analyst','viewer')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="analyst")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    source_type: Mapped[str] = mapped_column(String(40))  # user_input|uploaded_document|imported_csv|system_inference|verified_admin
    author: Mapped[str | None] = mapped_column(String(200), nullable=True)
    author_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reliability: Mapped[float] = mapped_column(Float)      # 0..1 heuristic weight, NOT a probability
    reliability_basis: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified")  # unverified|verified|flagged
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    excerpt: Mapped[str] = mapped_column(Text, default="")  # bounded excerpt of the submitted text
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(40), default="rules")
    extraction_status: Mapped[str] = mapped_column(String(30), default="done")
    risk_flags: Mapped[list] = mapped_column(JSON, default=list)
    simulated_time: Mapped[bool] = mapped_column(Boolean, default=False)  # demo back-dated timestamps


class Entity(Base):
    __tablename__ = "entities"
    __table_args__ = (UniqueConstraint("org_id", "canonical_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    canonical_key: Mapped[str] = mapped_column(String(300))
    entity_type: Mapped[str] = mapped_column(String(40), default="unknown")
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = (
        CheckConstraint("confidence >= 0 and confidence <= 100", name="ck_conf_range"),
        CheckConstraint("status in ('active','historical','pending','rejected','corrected','archived')", name="ck_status"),
        Index("ix_mem_lookup", "org_id", "entity_id", "attribute"),
        Index("ix_mem_status", "org_id", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"))
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    attribute: Mapped[str] = mapped_column(String(100))
    attribute_label: Mapped[str] = mapped_column(String(150), default="")
    value: Mapped[str] = mapped_column(String(500))
    value_norm: Mapped[str] = mapped_column(String(500))
    old_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    event_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    scope: Mapped[str | None] = mapped_column(String(100), nullable=True)       # e.g. schedule | delivery | assigned module
    permanence: Mapped[str | None] = mapped_column(String(20), nullable=True)   # permanent | temporary | None(unspecified)
    mode: Mapped[str | None] = mapped_column(String(30), nullable=True)         # e.g. remote
    speaker: Mapped[str | None] = mapped_column(String(200), nullable=True)
    speaker_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    evidence_type: Mapped[str] = mapped_column(String(30), default="statement")  # explicit_update|correction|statement|structured|inferred|claim
    excerpt: Mapped[str] = mapped_column(Text, default="")
    extraction_method: Mapped[str] = mapped_column(String(40), default="rules")
    extraction_confidence: Mapped[float] = mapped_column(Float, default=0.8)     # confidence in PARSING, not in truth
    confidence: Mapped[float] = mapped_column(Float, default=50.0)               # 0-100 heuristic trust score
    confidence_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    # --- valid time ---
    valid_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    date_precision: Mapped[str | None] = mapped_column(String(10), nullable=True)
    date_notes: Mapped[list] = mapped_column(JSON, default=list)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # --- transaction time ---
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)   # system received it
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # became believed (differs for approved pending)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)    # when valid_to last changed
    valid_to_history: Mapped[list] = mapped_column(JSON, default=list)  # [{valid_to, known_at}] bitemporal knowledge of valid_to
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    lifecycle: Mapped[str] = mapped_column(String(30), default="permanent_until_updated")
    validity_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_flags: Mapped[list] = mapped_column(JSON, default=list)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("memories.id", ondelete="SET NULL"), nullable=True)
    superseded_by_id: Mapped[int | None] = mapped_column(ForeignKey("memories.id", ondelete="SET NULL"), nullable=True)
    pending_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    entity = relationship("Entity", lazy="joined")
    source = relationship("Source", lazy="joined")


class MemorySource(Base):
    """Additional (corroborating) sources supporting a memory -> SUPPORTED_BY edges."""
    __tablename__ = "memory_sources"
    __table_args__ = (UniqueConstraint("memory_id", "source_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    memory_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    role: Mapped[str] = mapped_column(String(20), default="corroborating")
    excerpt: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MemoryVersion(Base):
    __tablename__ = "memory_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    memory_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    change_type: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Conflict(Base):
    __tablename__ = "conflicts"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    memory_a_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"))  # existing
    memory_b_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"))  # incoming
    conflict_type: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10), default="medium")
    explanation: Mapped[str] = mapped_column(Text, default="")
    recommended_resolution: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|resolved|auto_resolved
    resolution: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    memory_id: Mapped[int | None] = mapped_column(ForeignKey("memories.id", ondelete="SET NULL"), nullable=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"), nullable=True)
    outcome: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(40))
    decision_type: Mapped[str] = mapped_column(String(10), default="auto")  # auto | human
    statement: Mapped[str] = mapped_column(Text, default="")
    explanation: Mapped[str] = mapped_column(Text, default="")
    factors: Mapped[dict] = mapped_column(JSON, default=dict)
    related_memory_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (Index("ix_rel_org", "org_id", "rel_type"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    src_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"))
    dst_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"))
    rel_type: Mapped[str] = mapped_column(String(30))  # WORKS_ON|USES|MANAGES|DEPENDS_ON|PART_OF
    memory_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MemoryDependency(Base):
    """Explicit dependency of one memory on another entity/memory (used by impact analysis)."""
    __tablename__ = "memory_dependencies"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    memory_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    depends_on_entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id"))
    kind: Mapped[str] = mapped_column(String(20), default="confirmed")  # confirmed | potential


class VerificationRequest(Base):
    __tablename__ = "verification_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    memory_id: Mapped[int] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"))
    conflict_id: Mapped[int | None] = mapped_column(ForeignKey("conflicts.id", ondelete="SET NULL"), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    impact: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(25), default="open")  # open|awaiting_evidence|approved|rejected|coexisted
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(40), default="")
    object_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
