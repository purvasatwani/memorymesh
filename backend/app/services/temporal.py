"""Bitemporal logic.

valid time        valid_from .. valid_to           when the fact was true in the real world
transaction time  recorded_at / accepted_at /      when the system received / believed it
                  valid_to_history / superseded_at

visible(m, valid_at, known_at) answers: "was this memory believed by the system at known_at to
hold at valid_at?"  History is never deleted; supersession only closes valid_to and records when
that knowledge arrived (valid_to_history), so past beliefs can be reconstructed exactly.
"""
from __future__ import annotations
from ..database import utcnow
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Memory
from .extraction import MULTI_VALUED


def eff_start(m: Memory) -> datetime:
    return m.valid_from or m.observed_at or m.recorded_at


def _parse(x):
    return datetime.fromisoformat(x) if isinstance(x, str) else x


def valid_to_as_known(m: Memory, known_at: datetime) -> datetime | None:
    hist = m.valid_to_history or []
    if not hist:
        return m.valid_to if (m.closed_at is None or m.closed_at <= known_at) else None
    vt = None
    for h in hist:
        if _parse(h["known_at"]) <= known_at:
            vt = _parse(h["valid_to"]) if h["valid_to"] else None
    return vt


def set_valid_to(m: Memory, valid_to: datetime | None, now: datetime, note: str | None = None) -> bool:
    if m.valid_to == valid_to:
        return False
    m.valid_to = valid_to
    m.closed_at = now
    m.valid_to_history = [*(m.valid_to_history or []), {"valid_to": valid_to.isoformat() if valid_to else None, "known_at": now.isoformat()}]
    if note:
        m.date_notes = [*(m.date_notes or []), note]
    return True


def visible(m: Memory, valid_at: datetime, known_at: datetime) -> bool:
    if m.status in ("rejected", "pending"):
        return False
    if (m.accepted_at or m.recorded_at) > known_at:
        return False
    if m.status == "corrected" and m.superseded_at and m.superseded_at <= known_at:
        return False
    if m.archived_at and m.archived_at <= known_at:
        return False
    if eff_start(m) > valid_at:
        return False
    vt = valid_to_as_known(m, known_at)
    return vt is None or valid_at < vt


def snapshot(db: Session, org_id: int, valid_at: datetime | None = None, known_at: datetime | None = None, now: datetime | None = None) -> list[Memory]:
    now = now or utcnow()
    valid_at, known_at = valid_at or now, known_at or now
    rows = db.scalars(select(Memory).where(Memory.org_id == org_id)).all()
    return [m for m in rows if visible(m, valid_at, known_at)]


def context_key(m) -> tuple:
    return (m.scope, "temporary" if m.permanence == "temporary" else "base", m.mode == "remote")


def context_diff(a, b) -> list[str]:
    out = []
    if (a.scope or None) != (b.scope or None):
        out.append(f"scope differs ({a.scope or 'unspecified'} vs {b.scope or 'unspecified'})")
    if (a.permanence == "temporary") != (b.permanence == "temporary"):
        out.append(f"permanence differs ({a.permanence or 'unspecified'} vs {b.permanence or 'unspecified'})")
    if (a.mode == "remote") != (b.mode == "remote"):
        out.append(f"work mode differs ({a.mode or 'on-site/unspecified'} vs {b.mode or 'on-site/unspecified'})")
    return out


def relink_lineage(db: Session, org_id: int, entity_id: int, attribute: str, ctx, now: datetime) -> list[tuple[Memory, str]]:
    """Recompute valid_to / status / supersession links for one single-valued lineage."""
    if attribute in MULTI_VALUED:
        return []
    db.flush()  # session has autoflush off: make pending in-memory status changes visible to the query below
    rows = [m for m in db.scalars(select(Memory).where(Memory.org_id == org_id, Memory.entity_id == entity_id, Memory.attribute == attribute,
                                                         Memory.status.in_(("active", "historical")))).all()
            if context_key(m) == context_key(ctx)]
    rows.sort(key=lambda m: (eff_start(m), m.id))
    changes = []
    for i, m in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        explicit = m.valid_to if any("valid_to taken from" in n for n in (m.date_notes or [])) else None
        want = None
        if nxt and eff_start(nxt) > eff_start(m):
            want = min(explicit, eff_start(nxt)) if explicit else eff_start(nxt)
        else:
            want = explicit if explicit else (m.valid_to if m.valid_to and not nxt and not any("succe" in n for n in (m.date_notes or [])) else None)
        if nxt and set_valid_to(m, want, now, f"valid_to set to start of successor memory #{nxt.id}" if want and want != explicit else None):
            changes.append((m, f"valid_to -> {want.date() if want else 'open'} (successor #{nxt.id})"))
        elif not nxt and want != m.valid_to:
            set_valid_to(m, want, now)
        if nxt:
            if m.superseded_by_id != nxt.id:
                m.superseded_by_id, nxt.supersedes_id = nxt.id, m.id
                m.superseded_at = m.superseded_at or now
        else:
            m.superseded_by_id = None
        ended = m.valid_to is not None and m.valid_to <= now
        new_status = "historical" if (nxt or ended) else "active"
        if m.status != new_status:
            m.status = new_status
            changes.append((m, f"status -> {new_status}"))
    db.flush()
    return changes
