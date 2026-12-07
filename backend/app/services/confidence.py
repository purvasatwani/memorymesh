"""Explainable confidence engine (0-100).

confidence = 100 * clamp( w_s*S + w_e*E + w_r*R + w_c*C + w_x*X )  -  contradiction_penalty
  S  source reliability (0-1)            heuristic weight by source type/author, NOT a probability
  E  evidence strength                   explicit update 1.0 | structured 0.9 | statement 0.7 | correction 0.9 | claim 0.35 | inferred 0.4
  R  recency                             0.5 ** (age_days / half_life_days) floored at 0.25
  C  independent corroboration           1 - 0.6 ** n_independent_sources   (n=1 -> 0.40, 2 -> 0.64, 3 -> 0.78)
  X  context completeness                share of {entity, attribute, value, valid_from, scope/context known, author known}
  penalty = min(40, 20 * sum(reliability of credible opposing memories))   (open conflicts only)
Weights default 0.35/0.25/0.10/0.15/0.15 and are configurable per organisation.

The score is an ordinal trust heuristic. It is NOT a calibrated probability of truth.
It scores confidence in the FACT; extraction_confidence (parsing certainty) is stored separately.
"""
from __future__ import annotations
from datetime import datetime
from sqlalchemy import func, select, or_
from sqlalchemy.orm import Session
from ..models import Conflict, Memory, MemorySource, Source

EVIDENCE = {"explicit_update": 1.0, "structured": 0.9, "correction": 0.9, "statement": 0.7, "inferred": 0.4, "claim": 0.35}


def _half_life(lifecycle: str, cfg: dict) -> float:
    hl = cfg["lifecycle"]["recency_half_life_days"]
    return float(hl.get(lifecycle, hl["permanent_until_updated"]))


def compute(db: Session, m: Memory, cfg: dict, now: datetime) -> dict:
    w = cfg["confidence_weights"]
    src = db.get(Source, m.source_id)
    S = src.reliability if src else 0.3
    E = EVIDENCE.get(m.evidence_type, 0.6)
    ref = m.valid_from or m.observed_at or m.recorded_at
    age = max(0.0, (now - ref).total_seconds() / 86400)
    R = max(0.25, 0.5 ** (age / _half_life(m.lifecycle, cfg)))
    extra = db.scalar(select(func.count(func.distinct(MemorySource.source_id))).where(MemorySource.memory_id == m.id, MemorySource.source_id != m.source_id)) or 0
    n = 1 + extra
    C = 1 - 0.6 ** n
    known = [bool(m.entity_id), bool(m.attribute), bool(m.value), m.valid_from is not None,
             bool(m.scope or m.permanence or m.mode or m.speaker_role or m.attribute in ("location", "manager", "holder", "version") or m.attribute.endswith("_version")),
             bool(src and src.author)]
    X = sum(known) / len(known)
    comps = {"source": S, "evidence": E, "recency": R, "corroboration": C, "completeness": X}
    contrib = {k: round(100 * w[k] * v, 2) for k, v in comps.items()}
    base = sum(contrib.values())
    opp = db.execute(select(Conflict, Memory).join(Memory, or_(
        (Conflict.memory_a_id == m.id) & (Memory.id == Conflict.memory_b_id),
        (Conflict.memory_b_id == m.id) & (Memory.id == Conflict.memory_a_id)))
        .where(Conflict.status == "open", Conflict.conflict_type != "CONTEXT_DEPENDENT")).all()
    pen = 0.0
    pen_notes = []
    for c, other in opp:
        osrc = db.get(Source, other.source_id)
        r = osrc.reliability if osrc else 0.3
        pen += 20 * r
        pen_notes.append(f"open {c.conflict_type.lower().replace('_', ' ')} with memory #{other.id} (source reliability {r:.2f}) -{20 * r:.1f}")
    pen = min(40.0, pen)
    score = max(0.0, min(100.0, base - pen))
    return {"score": round(score, 1), "components": {k: round(v, 3) for k, v in comps.items()},
            "weights": w, "contributions": contrib, "contradiction_penalty": round(pen, 1), "penalty_notes": pen_notes,
            "corroborating_sources": n, "age_days": round(age, 1), "extraction_confidence": m.extraction_confidence,
            "notes": ["Heuristic trust score, not a calibrated probability.",
                      "Extraction confidence (parsing certainty) is reported separately from this fact-trust score."]}


def explain_change(old: dict | None, new: dict) -> str:
    if not old or "score" not in old:
        return f"Initial confidence {new['score']}/100."
    d = round(new["score"] - old["score"], 1)
    parts = []
    for k in new["contributions"]:
        dk = round(new["contributions"][k] - old.get("contributions", {}).get(k, 0), 1)
        if abs(dk) >= 0.1:
            parts.append(f"{k} {dk:+.1f}")
    dp = round(new["contradiction_penalty"] - old.get("contradiction_penalty", 0), 1)
    if abs(dp) >= 0.1:
        parts.append(f"contradiction penalty {-dp:+.1f}")
    return f"Confidence {old['score']} -> {new['score']} ({d:+.1f}): " + (", ".join(parts) or "no component changed")


def summarize(b: dict) -> list[str]:
    out = []
    c = b["components"]
    out.append(f"Source reliability {c['source']:.2f} ({'trusted' if c['source'] >= 0.8 else 'moderate' if c['source'] >= 0.55 else 'low'} source)")
    out.append(f"Evidence strength {c['evidence']:.2f}")
    out.append(f"Recency {c['recency']:.2f} (age {b['age_days']} days)")
    out.append(f"Corroboration {c['corroboration']:.2f} ({b['corroborating_sources']} independent source(s))")
    out.append(f"Context completeness {c['completeness']:.2f}")
    out.append(f"Contradiction penalty -{b['contradiction_penalty']}" if b["contradiction_penalty"] else "No unresolved conflicting evidence")
    return out
