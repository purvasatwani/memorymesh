from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..database import get_db, utcnow
from ..models import Entity, Memory, User
from ..schemas import ImpactIn, QueryIn
from ..security import current_user, require_role
from ..services import impact as impact_svc
from ..services import pipeline, retrieval
from ..services.entities import find_entity
from ..services.extraction import extract_facts
from ..services.graph import graph_store
from ..services.serialize import iso, ser_memory
from ..services.temporal import eff_start, snapshot, valid_to_as_known

router = APIRouter(prefix="/api", tags=["insight"])


@router.post("/query")
def query(body: QueryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return retrieval.answer(db, user.org_id, body.question, context_memory_ids=body.context_memory_ids)


@router.get("/graph")
def graph(valid_at: datetime | None = None, known_at: datetime | None = None, include_sources: bool = True, include_periods: bool = False,
          user: User = Depends(current_user), db: Session = Depends(get_db)):
    return graph_store.build(db, user.org_id, valid_at, known_at, include_sources=include_sources, include_periods=include_periods)


@router.get("/graph/consistency")
def consistency(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return graph_store.check_consistency(db, user.org_id)


@router.get("/graph/node/{node_id}")
def node(node_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    kind, ref = node_id[0], node_id[1:]
    if not ref.isdigit():
        raise HTTPException(400, "Bad node id")
    ref = int(ref)
    if kind == "e":
        e = db.get(Entity, ref)
        if not e or e.org_id != user.org_id:
            raise HTTPException(404, "Not found")
        mems = db.scalars(select(Memory).where(Memory.entity_id == ref)).unique().all()
        return {"type": "entity", "id": e.id, "name": e.name, "entity_type": e.entity_type, "aliases": e.aliases, "memories": [ser_memory(m) for m in mems]}
    if kind == "m":
        m = db.get(Memory, ref)
        if not m or m.org_id != user.org_id:
            raise HTTPException(404, "Not found")
        return {"type": "memory", **ser_memory(m, db, detail=True)}
    raise HTTPException(404, "Unsupported node type")


@router.get("/timemachine/snapshot")
def tm_snapshot(valid_at: datetime | None = None, known_at: datetime | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow()
    v, k = valid_at or now, known_at or now
    mems = snapshot(db, user.org_id, v, k, now)
    g = graph_store.build(db, user.org_id, v, k, include_sources=False)
    return {"valid_at": iso(v), "known_at": iso(k), "count": len(mems), "memories": [ser_memory(m) for m in sorted(mems, key=lambda m: (m.entity.name, m.attribute, eff_start(m)))],
            "graph": g}


@router.get("/timemachine/timeline")
def tm_timeline(entity_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = select(Memory).where(Memory.org_id == user.org_id, Memory.status.notin_(("rejected", "pending")))
    if entity_id: st = st.where(Memory.entity_id == entity_id)
    events = []
    for m in db.scalars(st).unique().all():
        label = f"{m.entity.name} \u2014 {m.attribute_label}: {m.value}"
        events.append({"date": iso(eff_start(m)), "kind": "valid_from", "memory_id": m.id, "label": label, "status": m.status})
        if m.valid_to:
            events.append({"date": iso(m.valid_to), "kind": "valid_to", "memory_id": m.id, "label": label, "status": m.status})
        events.append({"date": iso(m.accepted_at or m.recorded_at), "kind": "recorded", "memory_id": m.id, "label": label, "status": m.status})
    events.sort(key=lambda e: e["date"])
    return {"min": events[0]["date"] if events else None, "max": iso(utcnow()), "events": events}


def _key(m: Memory):
    return (m.entity_id, m.attribute, m.scope, m.permanence == "temporary", m.mode == "remote", m.value_norm if m.attribute in ("works_on", "uses", "depends_on") else "")


@router.get("/timemachine/compare")
def tm_compare(from_at: datetime, to_at: datetime, mode: str = Query("valid", pattern="^(valid|known)$"), user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = utcnow()
    if mode == "valid":
        a, b = snapshot(db, user.org_id, from_at, now, now), snapshot(db, user.org_id, to_at, now, now)
    else:
        a, b = snapshot(db, user.org_id, from_at, from_at, now), snapshot(db, user.org_id, to_at, to_at, now)
    ka, kb = {_key(m): m for m in a}, {_key(m): m for m in b}
    added = [ser_memory(kb[k]) for k in kb if k not in ka]
    removed = [ser_memory(ka[k]) for k in ka if k not in kb]
    changed = [{"before": ser_memory(ka[k]), "after": ser_memory(kb[k]),
                "explanation": f"{kb[k].entity.name} {kb[k].attribute_label}: '{ka[k].value}' \u2192 '{kb[k].value}'"} for k in ka if k in kb and ka[k].id != kb[k].id and ka[k].value_norm != kb[k].value_norm]
    return {"from": iso(from_at), "to": iso(to_at), "mode": mode, "added": added, "removed": removed, "changed": changed,
            "summary": f"{len(changed)} changed, {len(added)} added, {len(removed)} ended/removed"}


@router.post("/impact/analyze")
def impact(body: ImpactIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.entity_id:
        e = db.get(Entity, body.entity_id)
        if not e or e.org_id != user.org_id:
            raise HTTPException(404, "Entity not found")
        return {"preview": None, "impact": impact_svc.analyze(db, user.org_id, e.id)}
    if not body.statement:
        raise HTTPException(422, "Provide entity_id or statement")
    prev = pipeline.ingest(db, user.org_id, user.id, user.role, body.statement, source_name="Impact preview", source_type="user_input", dry_run=True)
    ent_impact = None
    for r in prev["results"]:
        ent_impact = r.get("impact")
    if ent_impact is None:
        facts, _ = extract_facts(body.statement)
        if facts:
            e = find_entity(db, user.org_id, facts[0].entity)
            if e:
                ent_impact = impact_svc.analyze(db, user.org_id, e.id, {"attribute": facts[0].attribute, "value": facts[0].value})
    return {"preview": prev, "impact": ent_impact}
