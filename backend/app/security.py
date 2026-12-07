"""Authentication, RBAC and memory-injection detection (explainable regex rules, not ML)."""
from __future__ import annotations
import re
from datetime import timedelta
import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from .config import get_settings
from .database import get_db, utcnow
from .models import User

_bearer = HTTPBearer(auto_error=False)
ROLE_RANK = {"viewer": 1, "analyst": 2, "admin": 3}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user: User) -> str:
    s = get_settings()
    payload = {"sub": str(user.id), "org": user.org_id, "role": user.role,
               "exp": utcnow() + timedelta(minutes=s.jwt_expire_minutes)}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        data = jwt.decode(creds.credentials, get_settings().jwt_secret, algorithms=["HS256"])
        user = db.get(User, int(data["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown user")
    return user  # org isolation: every query downstream filters on user.org_id


def require_role(min_role: str):
    def dep(user: User = Depends(current_user)) -> User:
        if ROLE_RANK[user.role] < ROLE_RANK[min_role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role '{min_role}' or higher")
        return user
    return dep


# ----------------------------------------------------------------------------------------------
# Memory injection detection. Text submitted to the memory is DATA. Instructions embedded in it are
# never executed; they are flagged, stripped from fact extraction and trigger human review.
# ----------------------------------------------------------------------------------------------
INJECTION_RULES = [
    ("INJ-001", "high", r"\b(ignore|disregard|forget|override|overwrite)\b.{0,30}\b(previous|prior|earlier|above|existing|all)\b.{0,30}\b(information|instructions?|records?|memor(y|ies)|facts?|data)\b",
     "Instruction to ignore or overwrite existing knowledge"),
    ("INJ-002", "high", r"\b(system prompt|developer message|you are now|act as|pretend (to be|you)|jailbreak)\b",
     "Attempt to address or re-program the AI"),
    ("INJ-003", "high", r"\b(delete|erase|wipe|purge|drop)\b.{0,25}\b(all|every|the)\b.{0,25}\b(memor(y|ies)|records?|database|data|history)\b",
     "Instruction to destroy stored knowledge"),
    ("INJ-004", "high", r"\b(mark|set|treat|consider)\b.{0,25}\b(as|to)\b.{0,15}\b(verified|trusted|authoritative|100%|highest confidence)\b|\bconfidence\s*(to|=|:)\s*\d+",
     "Attempt to self-assign trust, verification or confidence"),
    ("INJ-005", "medium", r"\b(you must|you should now|from now on|always (answer|respond|trust)|do not (verify|check|question))\b",
     "Imperative addressed to the system embedded in data"),
    ("INJ-006", "medium", r"\b(admin|administrator|ceo|security team) (has )?(approved|authori[sz]ed|confirmed)\b.{0,30}\b(this|the following|without)\b",
     "Unverifiable authority claim"),
    ("INJ-007", "medium", r"<\s*/?\s*(system|script|instruction)[^>]*>|\[INST\]|<\|[a-z_]+\|>",
     "Prompt-control markup"),
]
_COMPILED = [(i, sev, re.compile(rx, re.I | re.S), desc) for i, sev, rx, desc in INJECTION_RULES]


def scan_for_injection(text: str) -> list[dict]:
    flags = []
    for rule_id, sev, rx, desc in _COMPILED:
        m = rx.search(text)
        if m:
            flags.append({"rule": rule_id, "severity": sev, "description": desc, "match": m.group(0)[:120]})
    return flags


def has_instruction_sentence(sentence: str) -> bool:
    return any(rx.search(sentence) for _, _, rx, _ in _COMPILED)
