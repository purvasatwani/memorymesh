from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..database import get_db, utcnow
from ..models import AuditLog, Conflict, Decision, Entity, Memory, MemoryVersion, Source, User, VerificationRequest
from ..schemas import ExtractIn, MemoryIn, ResolveIn
from ..security import current_user, require_role
from ..services import confidence as conf
from ..services import files as filesvc
from ..services import gaps as gaps_svc
from ..services import pipeline
from ..services.common import audit, bump_cache, org_settings
from ..services.extraction import extract_facts
from ..services.lifecycle import archive_memory, delete_memory
from ..services.serialize import iso, ser_memory, ser_source
from ..services.temporal import snapshot
from ..security import scan_for_injection

router = APIRouter(prefix="/api", tags=["memory"])


def _mem(db: Session, user: User, mid: int) -> Memory:
    m = db.get(Memory, mid)
    if not m or m.org_id != user.org_id:  # org isolation: 404, never 403, to avoid leaking existence
        raise HTTPException(404, "Memory not found")
    return m


@router.post("/memories")
def create_memories(body: MemoryIn, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    if body.source_type == "verified_admin" and user.role != "admin":
        raise HTTPException(403, "Only admins can submit verified administrative updates")
    return pipeline.ingest(db, user.org_id, user.id, user.role, body.text, source_name=body.source_name, source_type=body.source_type,
                           author=body.author or (user.email if body.source_type != "user_input" else None), author_role=body.author_role,
                           observed_at=body.observed_at, dry_run=body.dry_run)


@router.post("/conflicts/detect")
def detect(body: MemoryIn, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    """Preview: runs the full decision engine inside a transaction that is rolled back. Nothing is stored."""
    return pipeline.ingest(db, user.org_id, user.id, user.role, body.text, source_name=body.source_name, source_type=body.source_type,
                           author=body.author, author_role=body.author_role, observed_at=body.observed_at, dry_run=True)


@router.post("/extract")
def extract(body: ExtractIn, user: User = Depends(current_user)):
    facts, unparsed = extract_facts(body.text, body.reference_date)
    return {"method": "rules", "llm_used": False, "facts": [f.to_dict() for f in facts], "unparsed_sentences": unparsed,
            "risk_flags": scan_for_injection(body.text)}


@router.post("/upload")
async def upload(file: UploadFile = File(...), author: str | None = Form(None), author_role: str | None = Form(None), dry_run: bool = Form(False),
                 user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    s = get_settings()
    data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    name = filesvc.safe_name(file.filename or "upload")
    try:
        ext, stype = filesvc.validate(name, data, s.max_upload_mb)
        text = filesvc.read_text(ext, data)
        facts, bad, stmt_text = (None, [], None)
        if ext == ".csv":
            facts, bad, stmt_text = filesvc.csv_facts(text)
            if stmt_text is not None:
                facts = None
                text_for_nlp = stmt_text
            else:
                text_for_nlp = text
        else:
            text_for_nlp = text
    except filesvc.FileError as exc:
        raise HTTPException(422, str(exc))
    if not text_for_nlp.strip():
        raise HTTPException(422, "No readable text found in the file")
    out = pipeline.ingest(db, user.org_id, user.id, user.role, text_for_nlp, source_name=name, source_type=stype, author=author, author_role=author_role,
                          facts=facts, unparsed=bad, dry_run=dry_run)
    out["file"] = {"name": name, "size_bytes": len(data), "type": ext}
    return out


@router.get("/memories")
def list_memories(q: str | None = None, status: str | None = None, entity_id: int | None = None, attribute: str | None = None, lifecycle: str | None = None,
                  min_conf: float | None = None, max_conf: float | None = None, source_type: str | None = None, limit: int = Query(200, le=1000), offset: int = 0,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = select(Memory).join(Entity, Entity.id == Memory.entity_id).where(Memory.org_id == user.org_id)
    if status: st = st.where(Memory.status == status)
    if entity_id: st = st.where(Memory.entity_id == entity_id)
    if attribute: st = st.where(Memory.attribute == attribute)
    if lifecycle: st = st.where(Memory.lifecycle == lifecycle)
    if min_conf is not None: st = st.where(Memory.confidence >= min_conf)
    if max_conf is not None: st = st.where(Memory.confidence <= max_conf)
    if source_type: st = st.join(Source, Source.id == Memory.source_id).where(Source.source_type == source_type)
    if q:
        like = f"%{q.lower()}%"
        st = st.where(or_(func.lower(Entity.name).like(like), func.lower(Memory.value).like(like), func.lower(Memory.attribute).like(like)))
    total = db.scalar(select(func.count()).select_from(st.subquery()))
    rows = db.scalars(st.order_by(Memory.recorded_at.desc(), Memory.id.desc()).limit(limit).offset(offset)).unique().all()
    return {"total": total, "items": [ser_memory(m) for m in rows]}


@router.get("/entities")
def entities(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": e.id, "name": e.name, "type": e.entity_type, "aliases": e.aliases} for e in db.scalars(select(Entity).where(Entity.org_id == user.org_id).order_by(Entity.name)).all()]


@router.get("/memories/{mid}")
def get_memory(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _mem(db, user, mid)
    d = ser_memory(m, db, detail=True)
    d["source"] = ser_source(m.source)
    d["confidence_summary"] = conf.summarize(m.confidence_breakdown) if m.confidence_breakdown else []
    d["conflicts"] = [{"id": c.id, "type": c.conflict_type, "status": c.status, "severity": c.severity, "explanation": c.explanation, "memory_a": c.memory_a_id, "memory_b": c.memory_b_id}
                      for c in db.scalars(select(Conflict).where(or_(Conflict.memory_a_id == mid, Conflict.memory_b_id == mid))).all()]
    d["decisions"] = [{"id": x.id, "outcome": x.outcome, "action": x.action, "explanation": x.explanation, "type": x.decision_type, "created_at": iso(x.created_at)}
                      for x in db.scalars(select(Decision).where(Decision.memory_id == mid).order_by(Decision.id)).all()]
    return d


@router.get("/memories/{mid}/history")
def history(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _mem(db, user, mid)
    lineage = db.scalars(select(Memory).where(Memory.org_id == user.org_id, Memory.entity_id == m.entity_id, Memory.attribute == m.attribute)
                         .order_by(Memory.recorded_at, Memory.id)).unique().all()
    versions = db.scalars(select(MemoryVersion).where(MemoryVersion.memory_id == mid).order_by(MemoryVersion.version)).all()
    return {"memory_id": mid, "lineage": [ser_memory(x) for x in sorted(lineage, key=lambda x: (x.valid_from or x.observed_at or x.recorded_at, x.id))],
            "versions": [{"version": v.version, "change_type": v.change_type, "reason": v.reason, "snapshot": v.snapshot, "recorded_at": iso(v.recorded_at)} for v in versions]}


@router.get("/memories/{mid}/confidence")
def confidence(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _mem(db, user, mid)
    fresh = conf.compute(db, m, org_settings(db, user.org_id), utcnow())
    return {"memory_id": mid, "stored": m.confidence_breakdown, "recomputed_now": fresh, "summary": conf.summarize(fresh),
            "formula": "confidence = 100*(0.35*source + 0.25*evidence + 0.10*recency + 0.15*corroboration + 0.15*completeness) - contradiction_penalty (weights configurable)",
            "caveat": "Heuristic trust score, not a calibrated probability. Extraction confidence is reported separately."}


@router.post("/memories/{mid}/reevaluate")
def reevaluate(mid: int, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    m = _mem(db, user, mid)
    pipeline.refresh_confidence(db, org_settings(db, user.org_id), m, utcnow(), "Manual re-evaluation")
    db.commit(); bump_cache(user.org_id)
    return {"memory_id": mid, "confidence": m.confidence, "breakdown": m.confidence_breakdown}


@router.post("/memories/{mid}/archive")
def archive(mid: int, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    m = _mem(db, user, mid)
    archive_memory(db, m, utcnow())
    audit(db, user.org_id, user.id, "memory.archive", "memory", mid)
    db.commit(); bump_cache(user.org_id)
    return {"archived": mid}


@router.delete("/memories/{mid}")
def remove(mid: int, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    m = _mem(db, user, mid)
    delete_memory(db, m, org_settings(db, user.org_id), utcnow(), user.id)
    db.commit()
    return {"deleted": mid}


# ---- conflicts & verification
def _needs_admin(db: Session, cfg: dict, m: Memory) -> bool:
    vr = db.scalars(select(VerificationRequest).where(VerificationRequest.memory_id == m.id)).first()
    return bool(m.attribute in cfg["sensitive_attributes"] or (vr and vr.impact) or m.risk_flags)


def _do_resolve(db: Session, user: User, mid: int, body: ResolveIn):
    m = _mem(db, user, mid)
    cfg = org_settings(db, user.org_id)
    if body.action in ("approve", "coexist") and user.role != "admin" and _needs_admin(db, cfg, m):
        raise HTTPException(403, "Sensitive, high-impact or flagged changes can only be approved by an admin")
    try:
        return pipeline.resolve_pending(db, user.org_id, user.id, m, body.action, body.note)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


def _ser_conflict(db: Session, c: Conflict) -> dict:
    a, b = db.get(Memory, c.memory_a_id), db.get(Memory, c.memory_b_id)
    vr = db.scalars(select(VerificationRequest).where(VerificationRequest.conflict_id == c.id)).first()
    return {"id": c.id, "type": c.conflict_type, "severity": c.severity, "status": c.status, "resolution": c.resolution, "explanation": c.explanation,
            "recommended_resolution": c.recommended_resolution, "created_at": iso(c.created_at), "resolved_at": iso(c.resolved_at),
            "existing": ser_memory(a) if a else None, "incoming": ser_memory(b) if b else None,
            "verification_request": {"id": vr.id, "status": vr.status, "reason": vr.reason, "impact": vr.impact, "note": vr.note} if vr else None,
            "actionable": c.status == "open" and bool(b and b.status == "pending")}


@router.get("/conflicts")
def conflicts(status: str | None = "open", conflict_type: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = select(Conflict).where(Conflict.org_id == user.org_id)
    if status and status != "all":
        st = st.where(Conflict.status == status) if status != "resolved" else st.where(Conflict.status.in_(("resolved", "auto_resolved")))
    if conflict_type: st = st.where(Conflict.conflict_type == conflict_type)
    return [_ser_conflict(db, c) for c in db.scalars(st.order_by(Conflict.id.desc()).limit(300)).all()]


@router.post("/conflicts/{cid}/resolve")
def resolve_conflict(cid: int, body: ResolveIn, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    c = db.get(Conflict, cid)
    if not c or c.org_id != user.org_id:
        raise HTTPException(404, "Conflict not found")
    if c.status != "open":
        raise HTTPException(409, "Conflict is already resolved")
    return _do_resolve(db, user, c.memory_b_id, body)


@router.get("/verifications")
def verifications(status: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = select(VerificationRequest).where(VerificationRequest.org_id == user.org_id)
    if status: st = st.where(VerificationRequest.status == status)
    out = []
    for v in db.scalars(st.order_by(VerificationRequest.id.desc())).all():
        m = db.get(Memory, v.memory_id)
        out.append({"id": v.id, "status": v.status, "reason": v.reason, "impact": v.impact, "note": v.note, "conflict_id": v.conflict_id,
                    "requested_at": iso(v.requested_at), "memory": ser_memory(m) if m else None})
    return out


@router.post("/verifications/{vid}/resolve")
def resolve_verification(vid: int, body: ResolveIn, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    v = db.get(VerificationRequest, vid)
    if not v or v.org_id != user.org_id:
        raise HTTPException(404, "Verification request not found")
    return _do_resolve(db, user, v.memory_id, body)


# ---- sources / decisions / audit / gaps / dashboard
@router.get("/sources")
def sources(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Source).where(Source.org_id == user.org_id).order_by(Source.id.desc()).limit(300)).all()
    counts = dict(db.execute(select(Memory.source_id, func.count()).where(Memory.org_id == user.org_id).group_by(Memory.source_id)).all())
    return [{**ser_source(s), "memory_count": counts.get(s.id, 0)} for s in rows]


@router.get("/sources/{sid}")
def source_detail(sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(Source, sid)
    if not s or s.org_id != user.org_id:
        raise HTTPException(404, "Source not found")
    mems = db.scalars(select(Memory).where(Memory.source_id == sid)).unique().all()
    return {**ser_source(s), "memories": [ser_memory(m) for m in mems],
            "decisions": [{"id": d.id, "outcome": d.outcome, "action": d.action, "explanation": d.explanation, "statement": d.statement}
                          for d in db.scalars(select(Decision).where(Decision.source_id == sid)).all()]}


@router.get("/decisions")
def decisions(limit: int = Query(100, le=500), outcome: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = select(Decision).where(Decision.org_id == user.org_id)
    if outcome: st = st.where(Decision.outcome == outcome)
    return [{"id": d.id, "memory_id": d.memory_id, "source_id": d.source_id, "outcome": d.outcome, "action": d.action, "type": d.decision_type,
             "statement": d.statement, "explanation": d.explanation, "factors": d.factors, "related_memory_ids": d.related_memory_ids, "created_at": iso(d.created_at)}
            for d in db.scalars(st.order_by(Decision.id.desc()).limit(limit)).all()]


@router.get("/audit")
def audit_log(limit: int = Query(100, le=500), user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    return [{"id": a.id, "user_id": a.user_id, "action": a.action, "object_type": a.object_type, "object_id": a.object_id, "details": a.details, "created_at": iso(a.created_at)}
            for a in db.scalars(select(AuditLog).where(AuditLog.org_id == user.org_id).order_by(AuditLog.id.desc()).limit(limit)).all()]


@router.get("/gaps")
def gaps(entity_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return gaps_svc.detect(db, user.org_id, entity_id)


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, now = user.org_id, utcnow()
    cfg = org_settings(db, org)
    cnt = dict(db.execute(select(Memory.status, func.count()).where(Memory.org_id == org).group_by(Memory.status)).all())
    active = db.scalars(select(Memory).where(Memory.org_id == org, Memory.status == "active")).all()
    mean = sum(m.confidence for m in active) / len(active) if active else 0.0
    open_c = db.scalar(select(func.count()).select_from(Conflict).where(Conflict.org_id == org, Conflict.status == "open")) or 0
    pend = db.scalar(select(func.count()).select_from(VerificationRequest).where(VerificationRequest.org_id == org, VerificationRequest.status.in_(("open", "awaiting_evidence")))) or 0
    low = sum(1 for m in active if m.confidence < cfg["low_confidence_threshold"])
    unc = sum(1 for m in active if m.validity_uncertain)
    gaps_n = len(gaps_svc.detect(db, org))
    cp, gp, up = min(30.0, 100 * open_c / max(1, len(active))), min(20.0, 4.0 * gaps_n), min(10.0, 100 * unc / max(1, len(active)))
    health = max(0.0, min(100.0, mean - cp - gp - up)) if active else None
    recent = db.scalars(select(Decision).where(Decision.org_id == org).order_by(Decision.id.desc()).limit(8)).all()
    return {"total_memories": sum(cnt.values()), "active": cnt.get("active", 0), "historical": cnt.get("historical", 0) + cnt.get("corrected", 0), "pending": cnt.get("pending", 0),
            "rejected": cnt.get("rejected", 0), "archived": cnt.get("archived", 0), "unresolved_conflicts": open_c, "pending_verifications": pend, "low_confidence": low,
            "knowledge_gaps": gaps_n, "uncertain_validity": unc, "mean_active_confidence": round(mean, 1),
            "knowledge_health": {"score": round(health, 1) if health is not None else None,
                                 "formula": "mean active confidence - min(30, conflicts/active*100) - min(20, 4*gaps) - min(10, uncertain/active*100)",
                                 "penalties": {"conflicts": round(cp, 1), "gaps": round(gp, 1), "uncertain_validity": round(up, 1)}},
            "recent_decisions": [{"id": d.id, "outcome": d.outcome, "action": d.action, "statement": d.statement[:140], "created_at": iso(d.created_at)} for d in recent]}
