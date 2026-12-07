"""Entity resolution: map surface names to one canonical entity per organisation."""
from __future__ import annotations
import re
from difflib import SequenceMatcher
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Entity
from .extraction import infer_type


def canonical_key(name: str) -> str:
    n = re.sub(r"^(the|our|a|an)\s+", "", name.strip(), flags=re.I)
    n = re.sub(r"[^\w\s\-]", "", n.lower())
    return re.sub(r"\s+", " ", n).strip()


def _tokens(key: str) -> frozenset[str]:
    return frozenset(key.split())


def find_entity(db: Session, org_id: int, name: str) -> Entity | None:
    key = canonical_key(name)
    ent = db.scalar(select(Entity).where(Entity.org_id == org_id, Entity.canonical_key == key))
    if ent:
        return ent
    # alias match, then order-insensitive token match, then very high fuzzy ratio
    cands = db.scalars(select(Entity).where(Entity.org_id == org_id)).all()
    for e in cands:
        if key in [canonical_key(a) for a in (e.aliases or [])]:
            return e
    for e in cands:
        if _tokens(e.canonical_key) == _tokens(key) and key:
            return e
    best, best_r = None, 0.0
    for e in cands:
        r = SequenceMatcher(None, e.canonical_key, key).ratio()
        # never fuzzy-merge short identifiers such as "server a" / "server b"
        if r > best_r and r >= 0.95 and len(key) >= 10:
            best, best_r = e, r
    return best


def resolve_entity(db: Session, org_id: int, name: str, etype: str | None = None) -> tuple[Entity, bool]:
    ent = find_entity(db, org_id, name)
    if ent:
        if name.strip() != ent.name and name.strip() not in (ent.aliases or []):
            ent.aliases = [*(ent.aliases or []), name.strip()]
        if ent.entity_type in ("unknown", "person") and etype and etype not in ("unknown", "person"):
            ent.entity_type = etype
        return ent, False
    ent = Entity(org_id=org_id, name=name.strip(), canonical_key=canonical_key(name), entity_type=etype or infer_type(name), aliases=[])
    db.add(ent)
    db.flush()
    return ent, True
