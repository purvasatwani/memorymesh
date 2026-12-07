"""Context-aware retrieval: entity + attribute + time + validity + confidence + provenance + conflicts.
Question understanding is rule-based (keyword/entity linking), the answer is composed deterministically
from stored memories. If evidence is missing the answer says so; nothing is invented."""
from __future__ import annotations
import calendar
import re
from ..database import utcnow
from datetime import datetime, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Conflict, Entity, Memory, Source
from . import confidence as conf
from . import gaps as gaps_svc
from .common import org_settings
from .extraction import find_dates, norm_value
from .serialize import iso, ser_memory
from .similarity import rank
from .temporal import eff_start, valid_to_as_known, visible

STOP = {"the", "a", "an", "of", "for", "to", "is", "was", "who", "what", "which", "does", "do", "did", "in", "on", "at", "use", "uses", "used", "currently", "version", "by", "and", "are", "has", "have", "with"}
ATTR_HINTS = [(r"approv", "approver"), (r"\bmanag|\blead(s|er)?\b|\bin charge", "manager"), (r"\bowner|\bown(s)?\b", "owner"),
              (r"deadline|due\b|due date", "deadline"), (r"\bwhere\b|locat|based|\bwork(s)? in\b|office", "location"),
              (r"status|delayed|complete|progress|discontinu|cancel", "status"), (r"depend", "depends_on"), (r"works? on|assigned", "works_on"),
              (r"\bceo\b|\bcto\b|\bcfo\b|\bcoo\b|\bciso\b", "holder"), (r"policy version|\bversion\b", "version")]


def _link_entity(db: Session, org_id: int, q: str) -> Entity | None:
    ql = re.sub(r"[^\w\s\-]", "", q.lower())
    qt = set(ql.split()) - STOP
    best, score = None, 0.0
    for e in db.scalars(select(Entity).where(Entity.org_id == org_id)).all():
        names = [e.canonical_key, *(re.sub(r"[^\w\s\-]", "", a.lower()) for a in (e.aliases or []))]
        for n in names:
            if re.search(rf"\b{re.escape(n)}\b", ql):
                s = 10 + len(n)
            else:
                nt = set(n.split()) - STOP
                s = 5 * len(nt & qt) / len(nt) if nt and len(nt & qt) >= 2 and len(nt & qt) / len(nt) >= 0.6 else 0
            if s > score:
                best, score = e, s
    return best


def _link_attr(q: str) -> str | None:
    m = re.search(r"\b([a-z][\w.+#-]*)\s+version\b", q.lower())
    if m and m.group(1) not in ("policy", "the", "which", "what", "a"):
        return f"{m.group(1)}_version"
    if re.search(r"\bversion\b", q.lower()) and not re.search(r"policy", q.lower()):
        return "__version__"
    for rx, attr in ATTR_HINTS:
        if re.search(rx, q.lower()):
            return attr
    return None


def _time(q: str, now: datetime) -> dict:
    t = {"valid_start": None, "valid_end": None, "known_at": None, "assumptions": [], "label": None}
    ds = find_dates(q, now)
    knowledge = bool(re.search(r"\b(know|knew|known|believe[d]?|record(ed)? at|as recorded)\b", q.lower()))
    if ds:
        d = ds[0]
        if d.year_inferred:
            t["assumptions"].append(f"No year given for '{d.text}': assumed {now.year}.")
        start = d.date
        end = datetime(start.year, start.month, calendar.monthrange(start.year, start.month)[1], 23, 59, 59) if d.precision == "month" else start.replace(hour=23, minute=59, second=59)
        t.update(valid_start=start, valid_end=end, label=re.sub(r"^(?i:on|in|since|during|as of|until|from|by)\s+", "", d.text))
        if knowledge:
            t["known_at"] = end
    return t


def _intent(q: str) -> str:
    ql = q.lower()
    if re.search(r"source|where did .* come from|who (said|reported|submitted)|provenance", ql):
        return "source"
    if re.search(r"last \d+ days|recent(ly)?|what changed|changes? (in|since)", ql):
        return "changes"
    if re.search(r"low confidence|least confident|uncertain|unreliable facts", ql):
        return "low_confidence"
    if re.search(r"outdated", ql) and "polic" in ql:
        return "outdated_policies"
    if re.search(r"unresolved|conflict|contradict", ql):
        return "conflicts"
    if re.search(r"\b(missing|gaps?|unknown|what do we not know)\b", ql):
        return "gaps"
    return "lookup"


def _conflicts_for(db: Session, mids: list[int]) -> list[dict]:
    if not mids:
        return []
    rows = db.scalars(select(Conflict).where((Conflict.memory_a_id.in_(mids)) | (Conflict.memory_b_id.in_(mids)))).all()
    return [{"id": c.id, "type": c.conflict_type, "severity": c.severity, "status": c.status, "explanation": c.explanation,
             "memory_a": c.memory_a_id, "memory_b": c.memory_b_id} for c in rows if c.status == "open" or c.conflict_type in ("PERSPECTIVE_DIFFERENCE", "CONTEXT_DEPENDENT")]


def _ctx_note(m: Memory) -> str:
    bits = [x for x in [m.scope and f"scope: {m.scope}", m.permanence, m.mode, m.speaker_role and f"per {m.speaker_role}"] if x]
    return f" ({', '.join(bits)})" if bits else ""


def answer(db: Session, org_id: int, question: str, now: datetime | None = None, context_memory_ids: list[int] | None = None) -> dict:
    now = now or utcnow()
    cfg = org_settings(db, org_id)
    q = question.strip()
    intent = _intent(q)
    tm = _time(q, now)
    known_at = tm["known_at"] or now
    ent = _link_entity(db, org_id, q)
    attr = _link_attr(q)
    all_m = db.scalars(select(Memory).where(Memory.org_id == org_id)).all()
    notes = list(tm["assumptions"])
    res = {"question": q, "intent": intent, "entity": ent.name if ent else None, "attribute": attr, "llm_used": False,
           "as_of": {"valid_start": iso(tm["valid_start"]), "valid_end": iso(tm["valid_end"]), "known_at": iso(known_at), "assumptions": notes},
           "supporting_memories": [], "sources": [], "confidence_explanation": [], "status": None, "contradictions": [], "missing_information": [], "answer": ""}

    def finish(ans: str, mems: list[Memory], status: str | None = None, missing: list | None = None):
        res["answer"] = ans
        res["supporting_memories"] = [ser_memory(m, db) for m in mems]
        sids = sorted({m.source_id for m in mems})
        res["sources"] = [{"id": s.id, "name": s.name, "source_type": s.source_type, "reliability": s.reliability, "verification_status": s.verification_status,
                           "author": s.author} for s in (db.get(Source, i) for i in sids) if s]
        if mems:
            top = max(mems, key=lambda m: m.confidence)
            res["confidence_explanation"] = [f"Highest-confidence supporting memory #{top.id}: {top.confidence:.0f}/100 (heuristic score, not a probability)."] + conf.summarize(top.confidence_breakdown) if top.confidence_breakdown else []
        res["status"] = status
        res["contradictions"] = _conflicts_for(db, [m.id for m in mems])
        res["missing_information"] = missing or []
        return res

    if intent == "source":
        ids = context_memory_ids or []
        mems = [m for m in all_m if m.id in ids] if ids else [m for m in all_m if ent and m.entity_id == ent.id and (not attr or m.attribute == attr) and visible(m, now, now)]
        if not mems:
            return finish("I could not tell which information you mean. Ask about a specific entity (e.g. 'What is the source of Server A's Python version?').", [], None, ["entity or memory reference"])
        parts = []
        for m in mems[:5]:
            s = db.get(Source, m.source_id)
            parts.append(f"{m.entity.name} / {m.attribute_label}: '{m.value}' comes from {s.source_type.replace('_', ' ')} '{s.name}'"
                         + (f" by {s.author}" if s.author else " (author unknown)") + f", submitted {s.submitted_at.date()}, source reliability {s.reliability:.2f}, {s.verification_status}.")
        return finish(" ".join(parts), mems, "current")

    if intent == "changes":
        m_ = re.search(r"(\d+)\s*days", q.lower())
        days = int(m_.group(1)) if m_ else 30
        since = now - timedelta(days=days)
        mems = sorted([m for m in all_m if m.recorded_at >= since and m.status not in ("rejected",)], key=lambda m: m.recorded_at, reverse=True)
        return finish(f"{len(mems)} memory change(s) were recorded in the last {days} days." + ("" if mems else " Nothing new was recorded."), mems[:25], "recent")

    if intent == "low_confidence":
        thr = cfg["low_confidence_threshold"]
        mems = sorted([m for m in all_m if m.status in ("active", "pending") and m.confidence < thr], key=lambda m: m.confidence)
        return finish(f"{len(mems)} memory(ies) have confidence below {thr}/100." + "".join(f"\n- {m.entity.name} / {m.attribute_label}: {m.value} ({m.confidence:.0f})" for m in mems[:10]), mems[:25], "current")

    if intent == "outdated_policies":
        pol = [m for m in all_m if m.entity.entity_type == "policy" and m.status in ("historical", "corrected")]
        cur = {m.entity_id for m in all_m if m.entity.entity_type == "policy" and m.status == "active"}
        names = sorted({m.entity.name for m in pol})
        return finish((f"Outdated policy records exist for: {', '.join(names)}. Their older versions are kept as history; the current versions are still active." if names
                       else "No policy has superseded or expired versions in the records.") + (" (Policies with no recorded version cannot be assessed.)" if not cur else ""),
                      pol[:25], "historical")

    if intent == "conflicts":
        opens = db.scalars(select(Conflict).where(Conflict.org_id == org_id, Conflict.status == "open")).all()
        mems, ents = [], set()
        want_type = "employee" if "employee" in q.lower() else ("policy" if "polic" in q.lower() else ("project" if "project" in q.lower() else None))
        for c in opens:
            for mid in (c.memory_a_id, c.memory_b_id):
                m = next((x for x in all_m if x.id == mid), None)
                if m and (not want_type or m.entity.entity_type == want_type) and (not ent or m.entity_id == ent.id):
                    mems.append(m); ents.add(m.entity.name)
        uniq = list({m.id: m for m in mems}.values())
        return finish(f"{len(opens) if not want_type and not ent else len(ents)} {'entity record(s)' if want_type else 'conflict(s)'} with unresolved conflicts: {', '.join(sorted(ents)) or 'none'}.", uniq, "conflict")

    if intent == "gaps":
        g = gaps_svc.detect(db, org_id, ent.id if ent else None, now)
        return finish(f"{len(g)} knowledge gap(s) found." + "".join(f"\n- {x['message']}" for x in g[:10]), [], "gap", g)

    # --- lookup
    if ent is None:
        pool = [m for m in all_m if m.status == "active"]
        sims = rank(q, [f"{m.entity.name} {m.attribute_label} {m.value}" for m in pool])
        top = [m for _, m in sorted(zip(sims, pool), key=lambda x: -x[0]) if _ > 0.35][:3]
        if not top:
            return finish("The records contain no evidence about that. No entity in the question matches a known entity.", [], "unknown", ["a recognised entity name"])
        notes.append("Entity not recognised; these are the closest matches by text similarity, not confirmed answers.")
        return finish("I could not identify the entity. Closest records: " + "; ".join(f"{m.entity.name} {m.attribute_label}: {m.value}" for m in top), top, "uncertain")
    if attr is None and ent.entity_type == "role":
        attr = "holder"
    if attr == "__version__":
        vs = sorted({m.attribute for m in all_m if m.entity_id == ent.id and (m.attribute.endswith("_version") or m.attribute == "version")})
        attr = vs[0] if len(vs) == 1 else None
    mine = [m for m in all_m if m.entity_id == ent.id and (attr is None or m.attribute == attr)]
    if tm["valid_start"]:
        s, e = tm["valid_start"], tm["valid_end"]
        sel = [m for m in mine if visible(m, e, known_at) or (visible(m, s, known_at))]
        mid = [m for m in mine if m.status not in ("rejected", "pending") and (m.accepted_at or m.recorded_at) <= known_at and eff_start(m) <= e
               and (valid_to_as_known(m, known_at) is None or valid_to_as_known(m, known_at) > s) and not (m.status == "corrected" and m.superseded_at and m.superseded_at <= known_at)]
        sel = list({m.id: m for m in sel + mid}.values())
        status = "historical" if e < now else "current"
        when = f"{'as known on' if tm['known_at'] else 'during'} {tm['label']}"
    else:
        sel = [m for m in mine if visible(m, now, now)]
        status, when = "current", "currently"
    pend = [m for m in mine if m.status == "pending"] if not tm["valid_start"] else []
    if not sel:
        if attr and ent:
            g = [x for x in gaps_svc.detect(db, org_id, ent.id, now) if x["missing_attribute"] == attr]
            if g:
                return finish(g[0]["message"], [], "gap", g)
        extra = f" There is an unverified pending claim that cannot be treated as fact." if pend else ""
        return finish(f"No valid memory for {ent.name}{' / ' + attr.replace('_', ' ') if attr else ''} {when}. The records do not contain this information.{extra}", pend, "unknown",
                      [f"{attr or 'any attribute'} for {ent.name}"])
    sel.sort(key=lambda m: (m.attribute, eff_start(m)))
    lines = []
    for m in sel:
        since = f" since {eff_start(m).date()}" if m.valid_from else ""
        until = f", valid until {m.valid_to.date()}" if m.valid_to and (not tm["valid_start"] or True) and m.status != "active" else ""
        lines.append(f"{ent.name} \u2014 {m.attribute_label}: {m.value}{_ctx_note(m)}{since}{until} [confidence {m.confidence:.0f}/100]")
    head = f"{ent.name} {when}: " if len(sel) == 1 else f"{len(sel)} valid records for {ent.name} {when}:\n"
    ans = head + ("\n".join(lines) if len(sel) > 1 else lines[0].split("\u2014 ", 1)[1])
    if len({(m.attribute, m.scope) for m in sel}) < len(sel) and any(m.speaker_role for m in sel):
        ans += "\nNote: these statements come from different perspectives/scopes and can all be valid."
    if pend:
        ans += f"\nUnverified pending claim(s) exist ({', '.join(m.value for m in pend)}); they are not treated as fact."
    if tm["valid_start"] and any(m.status in ("historical", "corrected") for m in sel):
        ans += "\n(Some of these are historical: they are no longer current.)"
    return finish(ans, sel + pend, status if not pend else "current_with_pending")
