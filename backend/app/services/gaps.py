"""Knowledge gap detection: expected-but-missing attributes per entity type (explicit schema, not guessing)."""
from __future__ import annotations
from ..database import utcnow
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Entity, Memory
from .temporal import visible

EXPECTED = {
    "event": [("approver", "who approved it"), ("owner", "who owns it")],
    "project": [("manager", "who manages it"), ("deadline", "its deadline")],
    "employee": [("location", "where they work")],
    "task": [("belongs_to", "which project it belongs to"), ("deadline", "its deadline")],
}


def detect(db: Session, org_id: int, entity_id: int | None = None, now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    q = select(Entity).where(Entity.org_id == org_id)
    if entity_id:
        q = q.where(Entity.id == entity_id)
    out = []
    mems = [m for m in db.scalars(select(Memory).where(Memory.org_id == org_id)).all() if visible(m, now, now)]
    by_ent: dict[int, set[str]] = {}
    for m in mems:
        by_ent.setdefault(m.entity_id, set()).add(m.attribute)
    for e in db.scalars(q).all():
        if e.id not in by_ent or e.entity_type not in EXPECTED:
            continue
        for attr, desc in EXPECTED[e.entity_type]:
            if attr not in by_ent[e.id]:
                out.append({"entity_id": e.id, "entity": e.name, "entity_type": e.entity_type, "missing_attribute": attr,
                            "message": f"Evidence for {e.name} exists, but {desc} cannot be identified from the available records.",
                            "action": f"Provide {attr.replace('_', ' ')} for {e.name}"})
    return out
