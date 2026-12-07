"""Knowledge graph built from the relational store (single source of truth) with NetworkX.
GraphStore is the abstraction boundary: a Neo4jGraphStore can implement the same two methods later."""
from __future__ import annotations
from ..database import utcnow
from datetime import datetime
from typing import Protocol
import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Conflict, Entity, Memory, MemorySource, Relationship, Source
from .common import cache_version
from .extraction import MULTI_VALUED
from .temporal import eff_start, snapshot, valid_to_as_known, visible


class GraphStore(Protocol):
    def build(self, db: Session, org_id: int, valid_at: datetime | None, known_at: datetime | None, **opts) -> dict: ...
    def check_consistency(self, db: Session, org_id: int) -> dict: ...


class NetworkXGraphStore:
    _cache: dict = {}

    def build(self, db: Session, org_id: int, valid_at: datetime | None = None, known_at: datetime | None = None,
              include_sources: bool = True, include_periods: bool = False, include_pending: bool = True) -> dict:
        now = utcnow()
        live = valid_at is None and known_at is None
        key = (org_id, cache_version(org_id), include_sources, include_periods, include_pending) if live else None
        if key and key in self._cache:
            return self._cache[key]
        v_at, k_at = valid_at or now, known_at or now
        g = nx.MultiDiGraph()
        mems = snapshot(db, org_id, v_at, k_at, now)
        if live and include_pending:
            mems += db.scalars(select(Memory).where(Memory.org_id == org_id, Memory.status == "pending")).all()
        mids = {m.id for m in mems}
        ents = {e.id: e for e in db.scalars(select(Entity).where(Entity.org_id == org_id)).all()}
        srcs = {s.id: s for s in db.scalars(select(Source).where(Source.org_id == org_id)).all()}
        used_ents: set[int] = set()

        def add_entity(eid: int):
            if eid in used_ents:
                return
            used_ents.add(eid)
            e = ents[eid]
            g.add_node(f"e{eid}", label=e.name, type="entity", entity_type=e.entity_type, ref_id=eid)

        for m in mems:
            add_entity(m.entity_id)
            vt = valid_to_as_known(m, k_at)
            label = f"{m.attribute_label or m.attribute}: {m.value}"
            g.add_node(f"m{m.id}", label=label, type="memory", ref_id=m.id, status=m.status, confidence=m.confidence,
                       conflict=False, valid_from=eff_start(m).isoformat(), valid_to=vt.isoformat() if vt else None,
                       historical=bool(vt and vt <= now), pending=m.status == "pending")
            g.add_edge(f"e{m.entity_id}", f"m{m.id}", label=(m.attribute_label or m.attribute), kind="HAS_MEMORY")
            if include_sources and m.source_id in srcs:
                s = srcs[m.source_id]
                g.add_node(f"s{s.id}", label=s.name[:40], type="source", ref_id=s.id, source_type=s.source_type, reliability=s.reliability)
                g.add_edge(f"m{m.id}", f"s{s.id}", label="SUPPORTED_BY", kind="SUPPORTED_BY")
            if include_periods:
                pid = f"p{m.id}"
                g.add_node(pid, label=f"{eff_start(m).date()} \u2192 {vt.date() if vt else 'open'}", type="period")
                g.add_edge(f"m{m.id}", pid, label="VALID_DURING", kind="VALID_DURING")
            if m.superseded_by_id and m.superseded_by_id in mids:
                g.add_edge(f"m{m.id}", f"m{m.superseded_by_id}", label="REPLACED_BY", kind="REPLACED_BY")
        if include_sources:
            for ms in db.scalars(select(MemorySource).where(MemorySource.memory_id.in_(mids or {0}))).all():
                s = srcs.get(ms.source_id)
                if s:
                    g.add_node(f"s{s.id}", label=s.name[:40], type="source", ref_id=s.id, source_type=s.source_type, reliability=s.reliability)
                    g.add_edge(f"m{ms.memory_id}", f"s{s.id}", label="SUPPORTED_BY", kind="SUPPORTED_BY")
        for r in db.scalars(select(Relationship).where(Relationship.org_id == org_id)).all():
            if r.memory_id in mids:
                add_entity(r.src_entity_id)
                add_entity(r.dst_entity_id)
                g.add_edge(f"e{r.src_entity_id}", f"e{r.dst_entity_id}", label=r.rel_type, kind=r.rel_type, memory_id=r.memory_id)
        if live:
            for c in db.scalars(select(Conflict).where(Conflict.org_id == org_id, Conflict.status == "open")).all():
                if c.memory_a_id in mids and c.memory_b_id in mids:
                    g.add_edge(f"m{c.memory_b_id}", f"m{c.memory_a_id}", label="CONFLICTS_WITH", kind="CONFLICTS_WITH", conflict_id=c.id)
                    for mid in (c.memory_a_id, c.memory_b_id):
                        g.nodes[f"m{mid}"]["conflict"] = True
        out = {"nodes": [{"id": n, **d} for n, d in g.nodes(data=True)],
               "edges": [{"id": f"{u}-{v}-{k}", "source": u, "target": v, **d} for u, v, k, d in g.edges(keys=True, data=True)],
               "stats": {"nodes": g.number_of_nodes(), "edges": g.number_of_edges(), "memories": len(mems),
                         "conflict_edges": sum(1 for *_, d in g.edges(data=True) if d.get("kind") == "CONFLICTS_WITH"),
                         "valid_at": v_at.isoformat(), "known_at": k_at.isoformat()}}
        if key:
            self._cache[key] = out
        return out

    def check_consistency(self, db: Session, org_id: int) -> dict:
        issues = []
        mem_ids = set(db.scalars(select(Memory.id).where(Memory.org_id == org_id)).all())
        for r in db.scalars(select(Relationship).where(Relationship.org_id == org_id)).all():
            if r.memory_id not in mem_ids:
                issues.append(f"relationship #{r.id} references missing memory #{r.memory_id}")
        for c in db.scalars(select(Conflict).where(Conflict.org_id == org_id)).all():
            if c.memory_a_id not in mem_ids or c.memory_b_id not in mem_ids:
                issues.append(f"conflict #{c.id} references a missing memory")
        src_ids = set(db.scalars(select(Source.id).where(Source.org_id == org_id)).all())
        active: dict[tuple, list[int]] = {}
        for m in db.scalars(select(Memory).where(Memory.org_id == org_id)).all():
            if m.source_id not in src_ids:
                issues.append(f"memory #{m.id} has no source (provenance broken)")
            if m.supersedes_id and m.supersedes_id not in mem_ids:
                issues.append(f"memory #{m.id} supersedes a missing memory")
            if m.status == "active" and m.attribute not in MULTI_VALUED:
                active.setdefault((m.entity_id, m.attribute, m.scope, m.permanence == "temporary", m.mode == "remote"), []).append(m.id)
        for k, ids in active.items():
            if len(ids) > 1:
                issues.append(f"{len(ids)} active memories in one single-valued lineage {k[:2]}: {ids}")
        g = self.build(db, org_id)
        node_ids = {n["id"] for n in g["nodes"]}
        for e in g["edges"]:
            if e["source"] not in node_ids or e["target"] not in node_ids:
                issues.append(f"dangling edge {e['id']}")
        return {"ok": not issues, "issues": issues, "nodes": g["stats"]["nodes"], "edges": g["stats"]["edges"]}


graph_store: GraphStore = NetworkXGraphStore()
