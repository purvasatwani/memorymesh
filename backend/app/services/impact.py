"""Memory Impact Prediction. Builds a dependency graph (NetworkX) from CONFIRMED relationship rows and
reports (a) confirmed direct dependents, (b) indirect/potential impacts that need verification."""
from __future__ import annotations
from ..database import utcnow
from datetime import datetime
import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Entity, Memory, Relationship
from .temporal import visible

WEIGHTS = {"employee": 2, "person": 1, "task": 2, "system_dependent": 3, "manager": 1, "deadline": 1, "decision": 1, "indirect": 1}
SEVERITY = [(12, "critical"), (7, "high"), (3, "medium"), (0, "low")]
SEV_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _graph(db: Session, org_id: int, now: datetime):
    g = nx.MultiDiGraph()
    ents = {e.id: e for e in db.scalars(select(Entity).where(Entity.org_id == org_id)).all()}
    mems = {m.id: m for m in db.scalars(select(Memory).where(Memory.org_id == org_id)).all()}
    for r in db.scalars(select(Relationship).where(Relationship.org_id == org_id)).all():
        m = mems.get(r.memory_id)
        if m and visible(m, now, now):
            g.add_edge(r.src_entity_id, r.dst_entity_id, rel=r.rel_type, memory_id=m.id, confidence=m.confidence)
    return g, ents, mems


def analyze(db: Session, org_id: int, entity_id: int, proposed: dict | None = None, now: datetime | None = None) -> dict:
    now = now or utcnow()
    g, ents, mems = _graph(db, org_id, now)
    target = ents[entity_id]
    confirmed, potential, score = [], [], 0.0

    def add(bucket, ent, rel, category, weight, via=None, mem_id=None, note=""):
        nonlocal score
        score += weight * (1.0 if bucket is confirmed else 0.5)
        bucket.append({"entity_id": ent.id if ent else None, "entity": ent.name if ent else None, "entity_type": ent.entity_type if ent else None,
                       "relationship": rel, "category": category, "via": via, "memory_id": mem_id, "note": note})

    if entity_id in g:
        for src, _, d in g.in_edges(entity_id, data=True):
            e, rel = ents[src], d["rel"]
            if rel == "WORKS_ON":
                add(confirmed, e, rel, "assigned_employee", WEIGHTS["employee"], mem_id=d["memory_id"], note="assigned to this entity")
            elif rel == "PART_OF":
                add(confirmed, e, rel, "linked_task", WEIGHTS["task"], mem_id=d["memory_id"], note="task belongs to this entity")
            elif rel == "DEPENDS_ON":
                add(confirmed, e, rel, "dependent_system", WEIGHTS["system_dependent"], mem_id=d["memory_id"], note="depends on this entity")
            elif rel == "MANAGES":
                add(confirmed, e, rel, "manager", WEIGHTS["manager"], mem_id=d["memory_id"], note="manages this entity")
            elif rel == "USES":
                add(confirmed, e, rel, "user_of", WEIGHTS["system_dependent"], mem_id=d["memory_id"], note="uses this entity")
        # indirect (depth 2): e.g. employees on tasks that belong to the entity
        direct_ids = {c["entity_id"] for c in confirmed}
        for did in list(direct_ids):
            if did in g:
                for src, _, d in g.in_edges(did, data=True):
                    if src not in direct_ids and src != entity_id:
                        add(potential, ents[src], d["rel"], "indirect", WEIGHTS["indirect"], via=ents[did].name, mem_id=d["memory_id"],
                            note=f"linked via {ents[did].name}; needs verification")
        for _, dst, d in g.out_edges(entity_id, data=True):
            add(potential, ents[dst], d["rel"], "downstream_resource", 1, mem_id=d["memory_id"],
                note="resource this entity relies on; may become unused or need reassignment")
    # records about the entity itself (deadlines, status, etc.) and about its tasks
    task_ids = {c["entity_id"] for c in confirmed if c["category"] == "linked_task"}
    affected_records = []
    for m in mems.values():
        if not visible(m, now, now):
            continue
        if m.entity_id == entity_id and m.attribute != "status":
            affected_records.append(m)
        elif m.entity_id in task_ids and m.attribute == "deadline":
            affected_records.append(m)
    for m in affected_records:
        cat = "deadline" if m.attribute == "deadline" else "record"
        if cat == "deadline":
            score += WEIGHTS["deadline"]
        confirmed.append({"entity_id": m.entity_id, "entity": ents[m.entity_id].name, "entity_type": ents[m.entity_id].entity_type,
                          "relationship": None, "category": cat, "via": None, "memory_id": m.id,
                          "note": f"{m.attribute_label or m.attribute}: {m.value}"})
    # related decisions: event entities whose name mentions the target
    for e in ents.values():
        if e.entity_type == "event" and target.canonical_key in e.canonical_key and e.id != entity_id:
            add(potential, e, None, "related_decision", WEIGHTS["decision"], note="event/decision mentions this entity; confirm whether it is still valid")
    sev = next(name for thr, name in SEVERITY if score >= thr)
    counts: dict[str, int] = {}
    for c in confirmed:
        counts[c["category"]] = counts.get(c["category"], 0) + 1
    steps = []
    if counts.get("manager"):
        steps.append(f"Confirm the change with the recorded manager(s) of {target.name}.")
    if counts.get("assigned_employee"):
        names = ", ".join(c["entity"] for c in confirmed if c["category"] == "assigned_employee")
        steps.append(f"Confirm reassignment for assigned people: {names}.")
    if counts.get("linked_task"):
        names = ", ".join(c["entity"] for c in confirmed if c["category"] == "linked_task")
        steps.append(f"Review linked tasks: {names}.")
    if counts.get("dependent_system"):
        steps.append("Notify owners of dependent systems before applying the change.")
    if counts.get("deadline"):
        steps.append("Review deadline records that depend on this entity.")
    if potential:
        steps.append("Verify the potential (indirect) impacts listed below; they are inferred from links, not confirmed.")
    if not steps:
        steps.append("No dependent records found; the change appears self-contained.")
    return {"entity_id": entity_id, "entity": target.name, "proposed_change": proposed, "severity": sev, "impact_score": round(score, 1),
            "confirmed": confirmed, "potential": potential, "counts": counts, "verification_steps": steps,
            "note": "Confirmed = explicit relationship/records in the memory graph. Potential = inferred (indirect link, downstream resource, name mention)."}
