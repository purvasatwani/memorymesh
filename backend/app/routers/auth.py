import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..database import get_db, utcnow
from ..limiter import limiter
from ..models import Organization, User
from ..schemas import LoginIn, RegisterIn, RoleIn, UserIn
from ..security import create_token, current_user, hash_password, require_role, verify_password
from ..services import demo
from ..services.common import audit

router = APIRouter(prefix="/api", tags=["auth"])
_rl = get_settings().rate_limit_public


def _user_out(u: User, org: Organization | None = None) -> dict:
    return {"id": u.id, "email": u.email, "role": u.role, "org_id": u.org_id, "org_name": org.name if org else None, "is_demo": bool(org and org.is_demo)}


@router.post("/auth/register")
@limiter.limit(_rl)
def register(request: Request, body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(409, "Email already registered")
    org = Organization(name=body.org_name, settings={})
    db.add(org); db.flush()
    u = User(org_id=org.id, email=body.email, password_hash=hash_password(body.password), role="admin")
    db.add(u); db.flush()
    audit(db, org.id, u.id, "auth.register", "user", u.id)
    db.commit()
    return {"token": create_token(u), "user": _user_out(u, org)}


@router.post("/auth/login")
@limiter.limit(_rl)
def login(request: Request, body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Invalid email or password")
    audit(db, u.org_id, u.id, "auth.login", "user", u.id)
    db.commit()
    return {"token": create_token(u), "user": _user_out(u, db.get(Organization, u.org_id))}


@router.get("/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _user_out(user, db.get(Organization, user.org_id))


@router.get("/users")
def list_users(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    return [_user_out(u) for u in db.scalars(select(User).where(User.org_id == user.org_id)).all()]


@router.post("/users")
def add_user(body: UserIn, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(409, "Email already registered")
    u = User(org_id=user.org_id, email=body.email, password_hash=hash_password(body.password), role=body.role)
    db.add(u); db.flush()
    audit(db, user.org_id, user.id, "user.create", "user", u.id, {"role": body.role})
    db.commit()
    return _user_out(u)


@router.patch("/users/{uid}")
def set_role(uid: int, body: RoleIn, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or u.org_id != user.org_id:
        raise HTTPException(404, "User not found")
    if u.id == user.id and body.role != "admin":
        raise HTTPException(400, "You cannot demote yourself")
    u.role = body.role
    audit(db, user.org_id, user.id, "user.role", "user", u.id, {"role": body.role})
    db.commit()
    return _user_out(u)


@router.delete("/users/{uid}")
def del_user(uid: int, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or u.org_id != user.org_id:
        raise HTTPException(404, "User not found")
    if u.id == user.id:
        raise HTTPException(400, "You cannot delete yourself")
    db.delete(u)
    audit(db, user.org_id, user.id, "user.delete", "user", uid)
    db.commit()
    return {"deleted": uid}


@router.post("/demo/session")
@limiter.limit(_rl)
def demo_session(request: Request, db: Session = Depends(get_db)):
    """Public sandbox: creates an isolated demo organisation preloaded with the base dataset."""
    if not get_settings().demo_enabled:
        raise HTTPException(404, "Demo mode disabled")
    cutoff = utcnow() - timedelta(hours=24)
    for old in db.scalars(select(Organization).where(Organization.is_demo.is_(True), Organization.created_at < cutoff)).all():
        demo.wipe_org_data(db, old.id)
        for u in db.scalars(select(User).where(User.org_id == old.id)).all():
            db.delete(u)
        db.delete(old)
    db.commit()
    org = Organization(name="Demo organisation", settings={}, is_demo=True)
    db.add(org); db.flush()
    u = User(org_id=org.id, email=f"demo-{secrets.token_hex(6)}@demo.local", password_hash=hash_password(secrets.token_urlsafe(16)), role="admin")
    db.add(u); db.commit()
    demo.load_base(db, org.id, u.id)
    return {"token": create_token(u), "user": _user_out(u, org)}
