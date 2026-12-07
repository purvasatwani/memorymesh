import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from ..config import get_settings
from ..database import get_db, utcnow
from ..models import (AuditLog, Conflict, Decision, Entity, Memory, Organization, Relationship, Source, User, VerificationRequest)
from ..schemas import DemoRunIn, SettingsIn
from ..security import current_user, require_role
from ..services import demo, similarity
from ..services.common import DEFAULT_SETTINGS, audit, bump_cache, merged, org_settings
from ..services.lifecycle import run_lifecycle
from ..services.llm import get_provider
from ..services.serialize import iso, ser_memory, ser_source

router = APIRouter(prefix="/api", tags=["admin"])
public = APIRouter(prefix="/api", tags=["health"])


@public.get("/health")
def health():
    return {"status": "ok", "time": iso(utcnow()), "environment": get_settings().environment}


@public.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": db.bind.dialect.name}


def _validate_settings(new: dict) -> dict:
    out = {}
    for k, v in new.items():
        if k not in DEFAULT_SETTINGS:
            raise HTTPException(422, f"Unknown setting '{k}'")
        base = DEFAULT_SETTINGS[k]
        if isinstance(base, float):
            if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise HTTPException(422, f"{k} must be a number between 0 and 1")
            v = float(v)
        elif isinstance(base, (int,)) and not isinstance(base, bool):
            if not isinstance(v, (int, float)) or v < 0 or v > 1000:
                raise HTTPException(422, f"{k} must be a number between 0 and 1000")
        elif isinstance(base, list) and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            raise HTTPException(422, f"{k} must be a list of strings")
        elif isinstance(base, dict) and not isinstance(v, dict):
            raise HTTPException(422, f"{k} must be an object")
        out[k] = v
    return out


@router.get("/settings")
def get_settings_api(user: User = Depends(current_user), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    p = get_provider()
    s = get_settings()
    return {"org_name": org.name, "is_demo": org.is_demo, "settings": org_settings(db, user.org_id), "defaults": DEFAULT_SETTINGS,
            "llm": {"configured_provider": s.llm_provider, "active": p.name, "available": p.available(), "model": s.llm_model if p.available() else None,
                    "note": "LLM is optional and configured via environment variables only. When inactive the deterministic rule engine is used."},
            "embeddings": {"backend": similarity.backend_name()}}


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    if body.org_name:
        org.name = body.org_name
    if body.settings is not None:
        org.settings = merged(org.settings or {}, _validate_settings(body.settings))
    audit(db, user.org_id, user.id, "settings.update", "organization", org.id, {"keys": list((body.settings or {}).keys())})
    db.commit(); bump_cache(user.org_id)
    return {"ok": True, "settings": org_settings(db, user.org_id)}


@router.post("/lifecycle/run")
def lifecycle(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    res = run_lifecycle(db, user.org_id, org_settings(db, user.org_id), utcnow(), user.id)
    db.commit()
    return res


@router.get("/export")
def export(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    o = user.org_id
    audit(db, o, user.id, "data.export"); db.commit()
    return {"exported_at": iso(utcnow()), "entities": [{"id": e.id, "name": e.name, "type": e.entity_type, "aliases": e.aliases} for e in db.scalars(select(Entity).where(Entity.org_id == o))],
            "memories": [ser_memory(m, db, detail=True) for m in db.scalars(select(Memory).where(Memory.org_id == o)).unique()],
            "sources": [ser_source(s) for s in db.scalars(select(Source).where(Source.org_id == o))],
            "conflicts": [{"id": c.id, "a": c.memory_a_id, "b": c.memory_b_id, "type": c.conflict_type, "status": c.status, "explanation": c.explanation} for c in db.scalars(select(Conflict).where(Conflict.org_id == o))],
            "decisions": [{"id": d.id, "memory_id": d.memory_id, "outcome": d.outcome, "action": d.action, "explanation": d.explanation, "created_at": iso(d.created_at)} for d in db.scalars(select(Decision).where(Decision.org_id == o))],
            "audit": [{"action": a.action, "object_type": a.object_type, "object_id": a.object_id, "created_at": iso(a.created_at)} for a in db.scalars(select(AuditLog).where(AuditLog.org_id == o))]}


@router.delete("/org/data")
def delete_all(confirm: bool = False, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "Pass confirm=true to permanently delete all memories, sources and entities")
    cfg = org_settings(db, user.org_id)
    demo.wipe_org_data(db, user.org_id, keep_audit=True)
    audit(db, user.org_id, user.id, "org.data_deleted", details={"retention": cfg["retention"]["audit"]})
    db.commit()
    return {"deleted": True, "audit_metadata_retained": True}


# ---- demo (only for sandbox orgs; real organisations can never be wiped via these endpoints)
def _demo_user(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)) -> User:
    org = db.get(Organization, user.org_id)
    if not org or not org.is_demo:
        raise HTTPException(403, "Demo controls are only available inside a demo organisation")
    return user


@router.get("/demo/scenarios")
def scenarios(user: User = Depends(current_user)):
    return [{"id": s["id"], "title": s["title"], "description": s["description"], "steps": [{"text": st["text"], "expected": st["expect"]} for st in s["steps"]]} for s in demo.SCENARIOS]


@router.post("/demo/load")
def demo_load(user: User = Depends(_demo_user), db: Session = Depends(get_db)):
    if db.scalar(select(Memory.id).where(Memory.org_id == user.org_id).limit(1)):
        return {"loaded": 0, "note": "Dataset already present. Use reset to start over."}
    return demo.load_base(db, user.org_id, user.id)


@router.post("/demo/run")
def demo_run(body: DemoRunIn, user: User = Depends(_demo_user), db: Session = Depends(get_db)):
    if not db.scalar(select(Memory.id).where(Memory.org_id == user.org_id).limit(1)):
        demo.load_base(db, user.org_id, user.id)
    return demo.run_scenarios(db, user.org_id, user.id, body.ids)


@router.post("/demo/reset")
def demo_reset(user: User = Depends(_demo_user), db: Session = Depends(get_db)):
    demo.wipe_org_data(db, user.org_id)
    out = demo.load_base(db, user.org_id, user.id)
    return {"reset": True, **out}


@router.post("/eval/run")
def eval_run(user: User = Depends(require_role("analyst"))):
    from evaluation.run_eval import run_all
    return run_all()


@router.get("/eval/report")
def eval_report(user: User = Depends(current_user)):
    import pathlib
    p = pathlib.Path(__file__).resolve().parents[2] / "evaluation" / "report.json"
    if not p.exists():
        raise HTTPException(404, "No evaluation report yet. Run the evaluation first.")
    return json.loads(p.read_text())
