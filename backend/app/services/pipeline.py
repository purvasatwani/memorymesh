"""Memory decision pipeline: extract -> resolve entities -> detect conflicts -> decide -> apply (atomically).

Decision outcomes: CREATE | REPLACE | MODIFY | COEXIST | REJECT | PENDING_VERIFICATION.
Every decision carries a human-readable explanation and the factors that produced it. All logic is
deterministic and rule-based (reproducible); no LLM participates in deciding."""
from __future__ import annotations
import hashlib
from dataclasses import dataclass, field
from ..database import utcnow
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import (Conflict, Decision, Entity, Memory, MemoryDependency, MemorySource, MemoryVersion, Relationship, Source,
                      VerificationRequest)
from ..security import scan_for_injection
from . import confidence as conf
from . import impact as impact_svc
from .common import audit, bump_cache, org_settings
from .entities import resolve_entity
from .extraction import ANTONYMS, MULTI_VALUED, ExtractedFact, extract_facts, infer_type, norm_value, split_sentences
from .lifecycle import classify
from .llm import get_provider
from .similarity import similarity, value_equivalent
from .temporal import context_diff, eff_start, relink_lineage, set_valid_to
from . import gaps as gaps_svc


@dataclass
class Cand:
    fact: ExtractedFact
    entity: Entity
    source: Source
    reliability: float
    flags: list[dict]
    observed_at: datetime
    value: str = ""
    value_norm: str = ""
    # context attributes (duck-typed like Memory for context_diff)
    scope: str | None = None
    permanence: str | None = None
    mode: str | None = None

    @property
    def start(self) -> datetime:
        return self.fact.valid_from or self.observed_at


@dataclass
class Plan:
    outcome: str
    action: str
    explanation: str
    target_id: int | None = None
    related_ids: list[int] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    factors: dict = field(default_factory=dict)
    pending_plan: dict | None = None
    impact: dict | None = None
    review_reasons: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ sources
def make_source(db: Session, org_id: int, cfg: dict, *, name: str, source_type: str, author: str | None, author_role: str | None,
                text: str, now: datetime, flags: list[dict], method: str, simulated: bool = False) -> Source:
    base = cfg["source_reliability"].get(source_type, 0.5)
    basis = [f"base {base:.2f} for source type '{source_type}'"]
    if source_type != "verified_admin":
        if not author:
            base = max(0.1, base - cfg["unknown_author_penalty"])
            basis.append(f"-{cfg['unknown_author_penalty']:.2f} unknown author")
        elif author_role:
            base = min(0.9, base + cfg["known_role_bonus"])
            basis.append(f"+{cfg['known_role_bonus']:.2f} author with stated role")
    src = Source(org_id=org_id, name=name[:300], source_type=source_type, author=author, author_role=author_role,
                 reliability=round(base, 2), reliability_basis="; ".join(basis),
                 verification_status="verified" if source_type == "verified_admin" else ("flagged" if flags else "unverified"),
                 submitted_at=now, excerpt=text[:2000], content_hash=hashlib.sha256(text.encode()).hexdigest(),
                 extraction_method=method, risk_flags=flags, simulated_time=simulated)
    db.add(src)
    db.flush()
    return src


# ------------------------------------------------------------------ versions & confidence
def record_version(db: Session, m: Memory, change_type: str, reason: str, now: datetime) -> None:
    n = (db.scalar(select(MemoryVersion.version).where(MemoryVersion.memory_id == m.id).order_by(MemoryVersion.version.desc()).limit(1)) or 0) + 1
    snap = {"value": m.value, "status": m.status, "confidence": m.confidence, "valid_from": m.valid_from.isoformat() if m.valid_from else None,
            "valid_to": m.valid_to.isoformat() if m.valid_to else None, "lifecycle": m.lifecycle, "source_id": m.source_id}
    db.add(MemoryVersion(org_id=m.org_id, memory_id=m.id, version=n, change_type=change_type, reason=reason, snapshot=snap, recorded_at=now))


def refresh_confidence(db: Session, cfg: dict, m: Memory, now: datetime, why: str) -> None:
    old = m.confidence_breakdown or {}
    new = conf.compute(db, m, cfg, now)
    explanation = conf.explain_change(old, new)
    hist = list(old.get("history", []))[-9:]
    if not old or abs(new["score"] - m.confidence) >= 0.1:
        hist.append({"at": now.isoformat(), "from": old.get("score"), "to": new["score"], "why": why, "explanation": explanation})
    new["history"] = hist
    changed = abs(new["score"] - (m.confidence if old else -1)) >= 0.1
    m.confidence, m.confidence_breakdown = new["score"], new
    if changed and old:
        record_version(db, m, "confidence", f"{why}. {explanation}", now)


# ------------------------------------------------------------------ decision logic
def _antonym(a: str, b: str) -> bool:
    return any({a, b} == pair for pair in ANTONYMS)


def _impact_for(db: Session, c: Cand, now: datetime) -> dict:
    return impact_svc.analyze(db, c.entity.org_id, c.entity.id, {"attribute": c.fact.attribute, "value": c.value}, now)


def evaluate(db: Session, cfg: dict, c: Cand, now: datetime) -> Plan:
    f = c.fact
    sensitive = f.attribute in cfg["sensitive_attributes"]
    admin_src = c.source.source_type == "verified_admin"
    trusted = c.reliability >= cfg["trust_threshold"]
    factors = {"source_type": c.source.source_type, "source_reliability": c.reliability, "evidence_type": f.evidence_type,
               "extraction_confidence": f.extraction_confidence, "sensitive_attribute": sensitive, "trusted_source": trusted,
               "risk_flags": [x["rule"] for x in c.flags]}
    rows = db.scalars(select(Memory).where(Memory.org_id == c.entity.org_id, Memory.entity_id == c.entity.id, Memory.attribute == f.attribute,
                                            Memory.status.in_(("active", "historical", "pending")))).all()
    accepted = [r for r in rows if r.status in ("active", "historical")]
    pending = [r for r in rows if r.status == "pending"]
    same_ctx = sorted([r for r in accepted if not context_diff(r, c)], key=lambda r: (eff_start(r), r.id))
    other_ctx = [r for r in accepted if context_diff(r, c)]
    latest = same_ctx[-1] if same_ctx else None
    multi = f.attribute in MULTI_VALUED

    def src_rel(m: Memory) -> float:
        s = db.get(Source, m.source_id)
        return s.reliability if s else 0.3

    def conflict(other: Memory, ctype: str, sev: str, expl: str, rec: str, status: str) -> dict:
        return {"other_id": other.id, "type": ctype, "severity": sev, "explanation": expl, "recommended": rec, "status": status}

    def hold(reasons: list[str], target: Memory | None, planned: str, ctype: str = "DIRECT_CONTRADICTION", sev: str = "high") -> Plan:
        confs = []
        if target is not None and not value_equivalent(target.value, c.value):
            confs.append(conflict(target, ctype, sev, f"{target.attribute_label or target.attribute}: recorded '{target.value}' vs claimed '{c.value}'. " + "; ".join(reasons),
                                  "request_verification", "open"))
        return Plan("PENDING_VERIFICATION", "HOLD_FOR_REVIEW",
                    "Held for human verification: " + "; ".join(reasons) + ". The memory is NOT applied until a reviewer approves it.",
                    target.id if target else None, [target.id] if target else [], confs, factors,
                    {"action": planned, "target_id": target.id if target else None}, review_reasons=reasons)

    def dup(target: Memory) -> Plan:
        sim = similarity(f.excerpt, target.excerpt)
        factors["excerpt_similarity"] = round(sim, 2)
        same_src = target.source_id == c.source.id
        return Plan("MODIFY", "CORROBORATE",
                    f"Duplicate: same entity, attribute, value and context as memory #{target.id} ('{target.value}'). No new memory was created; "
                    f"the new source was attached as {'a repeat from the same source' if same_src else 'independent corroboration'} (wording similarity {sim:.2f}).",
                    target.id, [target.id], [], factors)

    # --- 1. embedded instructions: never executed, always reviewed unless administratively verified
    if c.flags and not admin_src:
        names = ", ".join(sorted({x["rule"] for x in c.flags}))
        tgt = latest if (latest and latest.status == "active") else None
        reasons = [f"text contains embedded instruction(s) ({names}) - treated as data, not executed", f"source reliability {c.reliability:.2f}"]
        planned = "CLOSE_VALIDITY" if f.end_validity else ("SUPERSEDE" if tgt else "CREATE_NEW")
        return hold(reasons, tgt, planned, "UNRELIABLE", "high")

    # --- 2. explicit end-of-validity ("no longer uses X")
    if f.end_validity:
        pool = [r for r in accepted if r.status == "active" and value_equivalent(r.value, c.value)]
        if not pool:
            return Plan("REJECT", "DISCARD", f"Cannot end validity: no active memory for {c.entity.name} / {f.attribute_label} = '{c.value}'.", factors=factors)
        tgt = pool[-1]
        if c.reliability < src_rel(tgt) - cfg["replace_margin"]:
            return hold([f"closing statement source reliability {c.reliability:.2f} is below the memory's source ({src_rel(tgt):.2f})"], tgt, "CLOSE_VALIDITY", "UNRELIABLE", "medium")
        return Plan("MODIFY", "CLOSE_VALIDITY", f"Explicit statement ends validity of memory #{tgt.id} ('{tgt.value}') as of {c.start.date()}. History is kept; nothing is deleted.",
                    tgt.id, [tgt.id], [], factors)

    # --- 3. duplicates (same context, equivalent value) against accepted and pending memories
    for r in sorted(pending + accepted, key=lambda r: r.id, reverse=True):
        if not context_diff(r, c) and value_equivalent(r.value, c.value) and not f.change_claimed:
            if multi or r.status == "pending" or r is latest or any(x is r for x in same_ctx[-3:]):
                if r.status == "historical" and not multi and latest is not None and r is not latest and c.start >= eff_start(latest):
                    continue  # reverting to an older value is a change, not a duplicate
                return dup(r)

    # --- 4. sensitive attribute from an untrusted source / change claim without evidence
    reasons = []
    if sensitive and not trusted and not admin_src:
        reasons.append(f"'{f.attribute_label}' is a sensitive attribute and the source reliability ({c.reliability:.2f}) is below the trust threshold ({cfg['trust_threshold']:.2f})")
    if f.change_claimed:
        reasons.append("the statement claims a change but provides no new value or evidence")
    if reasons:
        tgt = latest if (latest and latest.status == "active") else None
        if f.evidence_type == "claim" and not admin_src:
            reasons.append("no authoritative evidence supplied")
        return hold(reasons, tgt, "SUPERSEDE" if tgt else "CREATE_NEW", "UNRELIABLE", "high")

    # --- 5. normal reasoning
    plan: Plan
    if multi:
        if not rows:
            plan = Plan("CREATE", "CREATE_NEW", f"No related memory; '{c.value}' recorded for {c.entity.name} / {f.attribute_label}.", factors=factors)
        else:
            plan = Plan("CREATE", "CREATE_NEW", f"'{f.attribute_label}' is multi-valued, so '{c.value}' is added alongside {len(accepted)} existing value(s) - no contradiction.", factors=factors)
    elif latest is None:
        if other_ctx:
            o = other_ctx[-1]
            diffs = context_diff(o, c)
            kind = "PERSPECTIVE_DIFFERENCE" if (o.speaker_role and c.fact.speaker_role and o.speaker_role != c.fact.speaker_role) or any("scope" in d for d in diffs) else "CONTEXT_DEPENDENT"
            plan = Plan("COEXIST", "COEXIST_CONTEXT",
                        f"Memory #{o.id} ('{o.value}') and the new value '{c.value}' describe different contexts ({'; '.join(diffs)}), so both can be valid. "
                        + (f"Perspectives: {o.speaker_role or 'unknown'} vs {c.fact.speaker_role or 'unknown'}." if kind == "PERSPECTIVE_DIFFERENCE" else ""),
                        o.id, [o.id], [conflict(o, kind, "low", "; ".join(diffs), "coexist", "auto_resolved")], factors)
        else:
            plan = Plan("CREATE", "CREATE_NEW", f"No related memory for {c.entity.name} / {f.attribute_label}; created.", factors=factors)
    else:
        plan = _decide_against(db, cfg, c, latest, same_ctx, other_ctx, sensitive, admin_src, trusted, factors, src_rel, conflict, hold)

    # --- 6. high-impact gate (human review for consequential changes)
    if plan.outcome in ("CREATE", "REPLACE", "MODIFY", "COEXIST") and f.attribute == "status" and c.value_norm in cfg["high_impact_values"]:
        rep = _impact_for(db, c, now)
        plan.impact = rep
        if not admin_src and impact_svc.SEV_RANK[rep["severity"]] >= impact_svc.SEV_RANK[cfg["impact_review_min_severity"]]:
            tgt = db.get(Memory, plan.target_id) if plan.target_id else None
            held = hold([f"high-impact change ('{c.value}') with {rep['severity']} impact: {len(rep['confirmed'])} confirmed and {len(rep['potential'])} potential dependent records"],
                        None, {"REPLACE": "SUPERSEDE"}.get(plan.outcome, plan.action))
            held.pending_plan = {"action": plan.action if plan.action != "HOLD_FOR_REVIEW" else "CREATE_NEW", "target_id": plan.target_id}
            held.impact, held.target_id = rep, plan.target_id
            held.conflicts = plan.conflicts if plan.outcome in ("REPLACE", "MODIFY") else []
            for cf in held.conflicts:
                cf["status"] = "open"
            return held
    return plan


def _decide_against(db, cfg, c: Cand, latest: Memory, same_ctx, other_ctx, sensitive, admin_src, trusted, factors, src_rel, conflict, hold) -> Plan:
    f = c.fact
    t_rel = src_rel(latest)
    factors["existing_source_reliability"] = t_rel
    factors["existing_confidence"] = latest.confidence
    s_c, s_l = c.start, eff_start(latest)
    if s_c < s_l:
        pred = [r for r in same_ctx if eff_start(r) <= s_c]
        if pred and value_equivalent(pred[-1].value, c.value):
            return Plan("MODIFY", "CORROBORATE", f"Older statement matches historical memory #{pred[-1].id}; corroboration added.", pred[-1].id, [pred[-1].id], [], factors)
        return Plan("COEXIST", "BACKFILL_HISTORICAL",
                    f"Late-arriving older information: this value was valid from {s_c.date()}, before the current memory #{latest.id} began ({s_l.date()}). "
                    f"Valid-time intervals do not overlap, so it is stored as history and the current value is unchanged.",
                    latest.id, [latest.id], [conflict(latest, "OUTDATED", "low", f"older than current memory (valid from {s_c.date()} < {s_l.date()})", "coexist", "auto_resolved")], factors)
    a, b = latest.value_norm, c.value_norm
    ctype = "SEMANTIC_CONTRADICTION" if _antonym(a, b) else "DIRECT_CONTRADICTION"
    can_override = c.reliability >= t_rel - cfg["replace_margin"]
    if f.evidence_type == "correction":
        if can_override or admin_src:
            return Plan("MODIFY", "CORRECT", f"Explicit correction of memory #{latest.id} ('{latest.value}' -> '{c.value}'). The incorrect belief is kept as history "
                        f"(marked corrected) so 'what did we believe before' remains answerable.", latest.id, [latest.id],
                        [conflict(latest, "OUTDATED", "medium", "corrected by explicit correction", "approve", "auto_resolved")], factors)
        return hold([f"correction source reliability {c.reliability:.2f} is lower than the original ({t_rel:.2f})"], latest, "CORRECT", ctype, "medium")
    if f.evidence_type == "explicit_update":
        if f.old_value and not value_equivalent(f.old_value, latest.value):
            return hold([f"the update says the previous value was '{f.old_value}' but the recorded current value is '{latest.value}'"], latest, "SUPERSEDE", ctype, "high")
        if can_override or admin_src:
            return Plan("REPLACE", "SUPERSEDE", f"Explicit update ({f.event_type or 'change'}): '{latest.value}' -> '{c.value}'. Source reliability {c.reliability:.2f} vs {t_rel:.2f} is sufficient. "
                        f"Memory #{latest.id} becomes historical (valid until {c.start.date()}), it is not deleted.", latest.id, [latest.id],
                        [conflict(latest, "OUTDATED", "low", "superseded by explicit update", "approve", "auto_resolved")], factors)
        return hold([f"update source reliability {c.reliability:.2f} is too far below the existing memory's source ({t_rel:.2f})"], latest, "SUPERSEDE", ctype, "high")
    # plain statement, different value, same context
    r1, r2 = latest.speaker_role, f.speaker_role
    if r1 and r2 and r1 != r2:
        return hold([f"{r1} and {r2} give different {f.attribute_label.lower()} statements for the same scope"], latest, "SUPERSEDE", "PERSPECTIVE_CONFLICT", "medium")
    if f.attribute == "status" and (not r1 or not r2 or r1 == r2) and can_override:
        return Plan("REPLACE", "SUPERSEDE", f"Status progression within the same scope/perspective: '{latest.value}' -> '{c.value}' (newer, comparable source).", latest.id, [latest.id],
                    [conflict(latest, "OUTDATED", "low", "newer status from the same perspective", "approve", "auto_resolved")], factors)
    gap = c.reliability - t_rel
    if gap >= cfg["strong_source_gap"] or (admin_src and gap >= 0):
        return Plan("REPLACE", "SUPERSEDE", f"New source is substantially more reliable ({c.reliability:.2f} vs {t_rel:.2f}) and newer; supersedes memory #{latest.id}.", latest.id, [latest.id],
                    [conflict(latest, "OUTDATED", "low", "superseded by a more reliable newer source", "approve", "auto_resolved")], factors)
    if c.reliability < cfg["reject_below"] and (t_rel - c.reliability) >= cfg["reject_gap"] and not sensitive:
        return Plan("REJECT", "REJECT_WEAK_SOURCE", f"Insufficient evidence: low-reliability source ({c.reliability:.2f}) contradicts a well-supported memory #{latest.id} "
                    f"(source {t_rel:.2f}, confidence {latest.confidence:.0f}) with no explicit update or corroboration. Stored as rejected for audit only.", latest.id, [latest.id],
                    [conflict(latest, "UNRELIABLE", "medium", "weak source contradicts strong memory", "reject", "auto_resolved")], factors)
    return hold([f"{'semantic' if ctype.startswith('SEM') else 'direct'} contradiction with memory #{latest.id}: '{latest.value}' vs '{c.value}'",
                 f"neither side is clearly stronger (reliability {t_rel:.2f} vs {c.reliability:.2f}) and no explicit update statement"], latest, "SUPERSEDE", ctype, "high")


# ------------------------------------------------------------------ apply
def _relations(db: Session, cfg: dict, m: Memory, f: ExtractedFact) -> None:
    for rel, src_name, dst_name in f.relations:
        if not dst_name or not src_name:
            continue
        se, _ = resolve_entity(db, m.org_id, src_name, infer_type(src_name) if rel != "USES" else None)
        de, _ = resolve_entity(db, m.org_id, dst_name, "technology" if rel == "USES" and f.attribute.endswith("_version") else None)
        db.add(Relationship(org_id=m.org_id, src_entity_id=se.id, dst_entity_id=de.id, rel_type=rel, memory_id=m.id))
        db.add(MemoryDependency(org_id=m.org_id, memory_id=m.id, depends_on_entity_id=de.id, kind="confirmed"))


def _insert(db: Session, cfg: dict, c: Cand, status: str, now: datetime, plan: Plan) -> Memory:
    f = c.fact
    m = Memory(org_id=c.entity.org_id, entity_id=c.entity.id, source_id=c.source.id, attribute=f.attribute, attribute_label=f.attribute_label,
               value=c.value, value_norm=c.value_norm, old_value=f.old_value, event_type=f.event_type, scope=c.scope, permanence=c.permanence,
               mode=c.mode, speaker=f.speaker, speaker_role=f.speaker_role, evidence_type=f.evidence_type, excerpt=f.excerpt[:1000],
               extraction_method=f.method, extraction_confidence=f.extraction_confidence, valid_from=f.valid_from, valid_to=None,
               date_precision=f.date_precision, date_notes=list(f.date_notes), observed_at=c.observed_at, recorded_at=now,
               accepted_at=None if status in ("pending", "rejected") else now, status=status, risk_flags=c.flags, valid_to_history=[],
               pending_plan=plan.pending_plan if status == "pending" else None)
    if f.valid_to:
        m.valid_to, m.closed_at = f.valid_to, now
        m.valid_to_history = [{"valid_to": f.valid_to.isoformat(), "known_at": now.isoformat()}]
    m.lifecycle = classify(m, now)
    db.add(m)
    db.flush()
    return m


def apply_plan(db: Session, cfg: dict, c: Cand, plan: Plan, user_id: int | None, now: datetime, statement: str) -> Memory | None:
    org = c.entity.org_id
    target = db.get(Memory, plan.target_id) if plan.target_id else None
    m: Memory | None = None
    why = f"{plan.outcome}/{plan.action}"
    if plan.action == "DISCARD":
        pass
    elif plan.action == "CORROBORATE":
        if not db.scalar(select(MemorySource.id).where(MemorySource.memory_id == target.id, MemorySource.source_id == c.source.id)) and target.source_id != c.source.id:
            db.add(MemorySource(memory_id=target.id, source_id=c.source.id, role="corroborating", excerpt=c.fact.excerpt[:500], added_at=now))
        db.flush()
        refresh_confidence(db, cfg, target, now, f"Corroborated by source #{c.source.id} ({c.source.source_type})")
        m = target
    elif plan.action == "CLOSE_VALIDITY":
        set_valid_to(target, c.start, now, "valid_to taken from explicit 'no longer' statement")
        target.status = "historical"
        target.lifecycle = classify(target, now)
        db.add(MemorySource(memory_id=target.id, source_id=c.source.id, role="closing", excerpt=c.fact.excerpt[:500], added_at=now))
        db.flush()
        record_version(db, target, "validity_closed", f"Validity ended {c.start.date()} by source #{c.source.id}", now)
        refresh_confidence(db, cfg, target, now, "Validity closed")
        m = target
    elif plan.action == "REJECT_WEAK_SOURCE":
        m = _insert(db, cfg, c, "rejected", now, plan)
        record_version(db, m, "rejected", plan.explanation, now)
    elif plan.action == "HOLD_FOR_REVIEW":
        m = _insert(db, cfg, c, "pending", now, plan)
        m.lifecycle = "pending_verification"
        record_version(db, m, "pending", "; ".join(plan.review_reasons), now)
    else:  # CREATE_NEW | SUPERSEDE | CORRECT | COEXIST_CONTEXT | BACKFILL_HISTORICAL
        _activate(db, cfg, c, plan, target, now, user_id)
        m = db.scalars(select(Memory).where(Memory.org_id == org, Memory.source_id == c.source.id).order_by(Memory.id.desc())).first()
    if m is not None and plan.action not in ("CORROBORATE", "CLOSE_VALIDITY", "DISCARD"):
        for cf in plan.conflicts:
            other = db.get(Memory, cf["other_id"])
            if other is None:
                continue
            db.add(Conflict(org_id=org, memory_a_id=other.id, memory_b_id=m.id, conflict_type=cf["type"], severity=cf["severity"],
                            explanation=cf["explanation"], recommended_resolution=cf["recommended"], status=cf["status"], created_at=now,
                            resolution=None if cf["status"] == "open" else cf["recommended"], resolved_at=None if cf["status"] == "open" else now))
        db.flush()
        if plan.action != "BACKFILL_HISTORICAL" or True:
            for cf in plan.conflicts:
                other = db.get(Memory, cf["other_id"])
                if other:
                    refresh_confidence(db, cfg, other, now, f"New {cf['type'].lower().replace('_', ' ')} evidence from source #{c.source.id}")
        if plan.action == "HOLD_FOR_REVIEW":
            first = db.scalars(select(Conflict).where(Conflict.memory_b_id == m.id).order_by(Conflict.id)).first()
            db.add(VerificationRequest(org_id=org, memory_id=m.id, conflict_id=first.id if first else None,
                                       reason="; ".join(plan.review_reasons), impact=plan.impact, status="open", requested_at=now))
        refresh_confidence(db, cfg, m, now, why)
    db.add(Decision(org_id=org, memory_id=m.id if (m is not None and plan.action != "DISCARD") else None, source_id=c.source.id,
                    outcome=plan.outcome, action=plan.action, statement=statement[:1000], explanation=plan.explanation,
                    factors=plan.factors, related_memory_ids=plan.related_ids, created_at=now))
    return m


def _activate(db: Session, cfg: dict, c: Cand, plan: Plan, target: Memory | None, now: datetime, user_id: int | None,
              existing: Memory | None = None) -> Memory:
    """Create (or activate an approved pending) memory and fix up the lineage."""
    f = c.fact
    status = "historical" if plan.action == "BACKFILL_HISTORICAL" else "active"
    if existing is not None:
        m = existing
        m.status, m.accepted_at, m.pending_plan = status, now, None
    else:
        m = _insert(db, cfg, c, status, now, plan)
    if plan.action == "CORRECT" and target is not None:
        target.status, target.superseded_at, target.superseded_by_id = "corrected", now, m.id
        m.supersedes_id = target.id
        if f.valid_from is None and target.valid_from is not None:
            m.valid_from, m.date_precision = target.valid_from, target.date_precision
            m.date_notes = [*(m.date_notes or []), f"valid_from inherited from corrected memory #{target.id}"]
        elif f.valid_from is None:  # correction applies retroactively from when the wrong belief started
            m.observed_at = target.observed_at
            m.date_notes = [*(m.date_notes or []), f"effective start inherited from corrected memory #{target.id} (retroactive correction)"]
        if target.valid_to and m.valid_to is None and any("valid_to taken from" in n for n in (target.date_notes or [])):
            m.valid_to, m.closed_at = target.valid_to, now
            m.valid_to_history = [{"valid_to": target.valid_to.isoformat(), "known_at": now.isoformat()}]
            m.date_notes = [*(m.date_notes or []), "valid_to carried over from corrected memory"]
        record_version(db, target, "corrected", f"Corrected by memory #{m.id} from source #{c.source.id}", now)
    _relations(db, cfg, m, f)
    changes = relink_lineage(db, m.org_id, m.entity_id, m.attribute, m, now)
    for other, desc in changes:
        if other.id != m.id:
            record_version(db, other, "superseded" if "status" in desc or "valid_to" in desc else "updated", desc, now)
    m.lifecycle = classify(m, now)
    record_version(db, m, "created" if existing is None else "approved", plan.explanation if existing is None else "Approved by reviewer", now)
    return m


# ------------------------------------------------------------------ public API
def _build_candidate(db: Session, org_id: int, f: ExtractedFact, src: Source, flags: list[dict], observed: datetime) -> Cand:
    ent, _ = resolve_entity(db, org_id, f.entity, f.entity_type)
    value = f.value if f.value is not None else "unknown (change claimed)"
    c = Cand(fact=f, entity=ent, source=src, reliability=src.reliability, flags=flags, observed_at=observed, value=value,
             value_norm=norm_value(value), scope=f.scope, permanence=f.permanence, mode=f.mode)
    return c


def ingest(db: Session, org_id: int, user_id: int | None, user_role: str, text: str, *, source_name: str, source_type: str = "user_input",
           author: str | None = None, author_role: str | None = None, observed_at: datetime | None = None, recorded_at: datetime | None = None,
           dry_run: bool = False, facts: list[ExtractedFact] | None = None, unparsed: list[str] | None = None,
           simulated: bool = False) -> dict:
    cfg = org_settings(db, org_id)
    now = recorded_at or utcnow()
    observed = observed_at or now
    method, llm_used = "rules", False
    if facts is None:
        facts, unparsed = extract_facts(text, observed)
        provider = get_provider()
        if not facts and provider.available():
            for d in provider.extract_facts(text):
                if d.get("entity") and d.get("attribute") and d.get("value"):
                    facts.append(ExtractedFact(str(d["entity"]), infer_type(str(d["entity"])), str(d["attribute"]).lower().replace(" ", "_"), str(d["attribute"]),
                                               str(d["value"]), old_value=d.get("old_value"), extraction_confidence=0.6, rule="llm", excerpt=text[:300],
                                               method=f"llm:{provider.name}"))
            if facts:
                method, llm_used = f"llm:{provider.name}", True
    elif facts and facts[0].method.startswith("csv"):
        method = "csv"
    flags = scan_for_injection(text)
    src = make_source(db, org_id, cfg, name=source_name, source_type=source_type, author=author, author_role=author_role, text=text, now=now,
                      flags=flags, method=method, simulated=simulated)
    results = []
    for f in facts:
        f.excerpt = f.excerpt or text[:300]
        if f.value is None and not f.change_claimed:
            plan = Plan("REJECT", "DISCARD", "No value could be extracted from the statement; nothing was stored (missing information is never invented).")
            apply_plan_stub = Decision(org_id=org_id, memory_id=None, source_id=src.id, outcome=plan.outcome, action=plan.action,
                                       statement=f.excerpt[:1000], explanation=plan.explanation, factors={}, related_memory_ids=[], created_at=now)
            db.add(apply_plan_stub)
            results.append({"fact": f.to_dict(), "decision": {"outcome": plan.outcome, "action": plan.action, "explanation": plan.explanation, "factors": {}},
                            "memory_id": None, "conflicts": [], "impact": None, "risk_flags": flags, "confidence": None})
            continue
        if f.extraction_confidence < cfg["min_extraction_confidence"]:
            plan = Plan("REJECT", "DISCARD", f"Extraction confidence {f.extraction_confidence:.2f} is below the minimum {cfg['min_extraction_confidence']:.2f}.")
            db.add(Decision(org_id=org_id, source_id=src.id, outcome="REJECT", action="DISCARD", statement=f.excerpt[:1000], explanation=plan.explanation, created_at=now))
            results.append({"fact": f.to_dict(), "decision": {"outcome": "REJECT", "action": "DISCARD", "explanation": plan.explanation, "factors": {}},
                            "memory_id": None, "conflicts": [], "impact": None, "risk_flags": flags, "confidence": None})
            continue
        c = _build_candidate(db, org_id, f, src, flags, observed)
        plan = evaluate(db, cfg, c, now)
        m = apply_plan(db, cfg, c, plan, user_id, now, f.excerpt)
        conf_rows = db.scalars(select(Conflict).where(Conflict.memory_b_id == m.id)).all() if (m and plan.action not in ("CORROBORATE", "CLOSE_VALIDITY")) else []
        results.append({"fact": f.to_dict(), "decision": {"outcome": plan.outcome, "action": plan.action, "explanation": plan.explanation, "factors": plan.factors},
                        "memory_id": m.id if m else None, "memory_status": m.status if m else None,
                        "conflicts": [{"id": x.id, "type": x.conflict_type, "severity": x.severity, "explanation": x.explanation, "status": x.status, "with_memory": x.memory_a_id} for x in conf_rows],
                        "impact": plan.impact, "risk_flags": flags, "confidence": m.confidence if m else None,
                        "confidence_breakdown": (m.confidence_breakdown if m else None), "entity_id": c.entity.id,
                        "knowledge_gaps": gaps_svc.detect(db, org_id, c.entity.id, now) if m and m.status != "rejected" else []})
    if not facts:
        db.add(Decision(org_id=org_id, source_id=src.id, outcome="REJECT", action="DISCARD", statement=text[:1000],
                        explanation="No structured fact could be extracted; nothing was stored.", created_at=now))
    src.extraction_status = "done" if facts else "no_facts"
    audit(db, org_id, user_id, "memory.ingest" if not dry_run else "memory.preview", "source", src.id,
          {"facts": len(facts), "outcomes": [r["decision"]["outcome"] for r in results], "flags": [x["rule"] for x in flags]})
    out = {"source": {"id": src.id, "name": src.name, "type": src.source_type, "reliability": src.reliability, "reliability_basis": src.reliability_basis,
                      "verification_status": src.verification_status},
           "extraction": {"method": method, "llm_used": llm_used, "fallback_note": None if llm_used else "Deterministic rule-based extraction was used; no LLM was invoked.",
                          "facts_found": len(facts), "unparsed_sentences": unparsed or []},
           "risk_flags": flags, "results": results, "dry_run": dry_run}
    if dry_run:
        db.rollback()
        for r in out["results"]:
            r["memory_id"] = None
        out["source"]["id"] = None
    else:
        db.commit()
        bump_cache(org_id)
    return out


def resolve_pending(db: Session, org_id: int, user_id: int | None, m: Memory, action: str, note: str | None, now: datetime | None = None) -> dict:
    cfg = org_settings(db, org_id)
    now = now or utcnow()
    if m.status != "pending":
        raise ValueError("memory is not pending verification")
    vr = db.scalars(select(VerificationRequest).where(VerificationRequest.memory_id == m.id, VerificationRequest.status.in_(("open", "awaiting_evidence")))).first()
    confs = db.scalars(select(Conflict).where(Conflict.memory_b_id == m.id, Conflict.status == "open")).all()
    plan_d = m.pending_plan or {"action": "CREATE_NEW", "target_id": None}
    target = db.get(Memory, plan_d.get("target_id")) if plan_d.get("target_id") else None
    if target is not None and target.status not in ("active", "historical"):
        target = None
    f_dummy = None
    result = {"memory_id": m.id, "action": action}
    if action == "request_verification":
        if vr:
            vr.status, vr.note = "awaiting_evidence", note
        decision = ("PENDING_VERIFICATION", "REQUEST_EVIDENCE", f"Reviewer requested additional evidence. {note or ''}".strip())
    elif action == "reject":
        m.status, m.accepted_at = "rejected", None
        m.lifecycle = "historical"
        for cf in confs:
            cf.status, cf.resolution, cf.resolved_at, cf.resolved_by = "resolved", "reject", now, user_id
        if vr:
            vr.status, vr.note, vr.resolved_at, vr.resolved_by = "rejected", note, now, user_id
        record_version(db, m, "rejected", f"Rejected by reviewer. {note or ''}", now)
        if target:
            refresh_confidence(db, cfg, target, now, "Competing claim rejected by reviewer")
        decision = ("REJECT", "HUMAN_REJECT", f"Reviewer rejected the pending memory. {note or ''}".strip())
    elif action in ("approve", "coexist"):
        src = db.get(Source, m.source_id)
        fact = ExtractedFact(entity=m.entity.name, entity_type=m.entity.entity_type, attribute=m.attribute, attribute_label=m.attribute_label,
                             value=m.value, old_value=m.old_value, event_type=m.event_type, evidence_type=m.evidence_type, scope=m.scope,
                             permanence=m.permanence, mode=m.mode, speaker=m.speaker, speaker_role=m.speaker_role, valid_from=m.valid_from,
                             valid_to=m.valid_to, excerpt=m.excerpt)
        # rebuild relations from the stored excerpt (pending rows do not create graph edges until approved)
        from .extraction import extract_sentence
        again = extract_sentence(m.excerpt, m.observed_at or now)
        if again and again.attribute == m.attribute:
            fact.relations = again.relations
        c = Cand(fact=fact, entity=m.entity, source=src, reliability=src.reliability, flags=m.risk_flags or [], observed_at=m.observed_at or now,
                 value=m.value, value_norm=m.value_norm, scope=m.scope, permanence=m.permanence, mode=m.mode)
        if action == "coexist":
            m.scope = f"{m.scope or 'general'} (parallel view)"
            c.scope = m.scope
            plan = Plan("COEXIST", "COEXIST_CONTEXT", "Reviewer decided both statements can be valid; stored as a parallel view.")
            _activate(db, cfg, c, plan, None, now, user_id, existing=m)
            res, label = "coexist", "HUMAN_COEXIST"
        else:
            pa = plan_d.get("action", "CREATE_NEW")
            if pa == "CLOSE_VALIDITY" and target:
                set_valid_to(target, c.start, now, "valid_to taken from explicit 'no longer' statement (approved)")
                target.status = "historical"
                m.status, m.archived_at = "archived", now
                record_version(db, target, "validity_closed", "Approved by reviewer", now)
            else:
                plan = Plan("REPLACE" if pa == "SUPERSEDE" else "CREATE", pa if pa in ("SUPERSEDE", "CORRECT", "COEXIST_CONTEXT", "BACKFILL_HISTORICAL") else "CREATE_NEW",
                            "Approved by reviewer.", target.id if target else None)
                _activate(db, cfg, c, plan, target, now, user_id, existing=m)
            res, label = "approve", "HUMAN_APPROVE"
        for cf in confs:
            cf.status, cf.resolution, cf.resolved_at, cf.resolved_by = "resolved", res, now, user_id
        if vr:
            vr.status, vr.note, vr.resolved_at, vr.resolved_by = ("coexisted" if action == "coexist" else "approved"), note, now, user_id
        refresh_confidence(db, cfg, m, now, f"Approved by reviewer ({action})")
        if target:
            refresh_confidence(db, cfg, target, now, "Competing claim resolved")
        decision = ("REPLACE" if action == "approve" and target else ("COEXIST" if action == "coexist" else "CREATE"), label,
                    f"Reviewer chose '{action}'. {note or ''}".strip())
    else:
        raise ValueError("unknown action")
    db.add(Decision(org_id=org_id, memory_id=m.id, source_id=m.source_id, outcome=decision[0], action=decision[1], decision_type="human",
                    statement=m.excerpt[:1000], explanation=decision[2], factors={"reviewer_user_id": user_id}, related_memory_ids=[plan_d.get("target_id")] if plan_d.get("target_id") else [], created_at=now))
    audit(db, org_id, user_id, f"verification.{action}", "memory", m.id, {"note": note})
    db.commit()
    bump_cache(org_id)
    result.update({"status": m.status, "outcome": decision[0], "explanation": decision[2]})
    return result
