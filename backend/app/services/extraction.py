"""Deterministic, rule-based fact extraction (method name: "rules").

This is NOT an LLM. It is an ordered list of regex rules covering enterprise statements
(versions, locations, managers, assignments, statuses, deadlines, events, executive roles).
Missing information stays None ("unknown") - nothing is invented, except a clearly flagged
year assumption for dates written without a year.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from ..database import utcnow
from datetime import datetime

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
          "sep": 9, "oct": 10, "nov": 11, "dec": 12}
MONTH_RE = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
PREP = r"(?P<prep>(?i:on|in|since|during|as of|until|till|from|effective|by|for)\s+)?"
DATE_RE = re.compile(
    PREP + r"(?:(?P<iy>\d{4})-(?P<im>\d{2})-(?P<id>\d{2})"
    r"|(?P<d>\d{1,2})(?:st|nd|rd|th)?\s+(?P<m>" + MONTH_RE + r")\b(?:,?\s+(?P<y>\d{4}))?"
    r"|(?P<m2>" + MONTH_RE + r")\.?\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y2>\d{4}))?"
    r"|(?P<m3>" + MONTH_RE + r")\b(?:,?\s+(?P<y3>\d{4}))?(?=\s*[,:\-?.!]|\s+(?:[A-Za-z])|\s*$)" + r")")
LEADING_MONTH = re.compile(r"^\s*(?P<m3>" + MONTH_RE + r")\s*[:\-–]\s*")

STATUS_WORDS = (r"on track|on schedule|at risk|delayed|incomplete|completed|complete|done|finished|delivered|launched|"
                r"discontinued|cancelled|canceled|paused|on hold|blocked|approved|deprecated|retired|terminated|"
                r"decommissioned|suspended|shut down|in progress|inactive|active")
STATUS_NORM = {"canceled": "cancelled", "completed": "complete", "done": "complete", "finished": "complete",
               "on schedule": "on track"}
STATUS_SCOPE = {"delayed": "schedule", "on track": "schedule", "at risk": "schedule", "complete": "delivery",
                "incomplete": "delivery", "delivered": "delivery", "launched": "delivery"}
SCOPE_NORM = {"overall delivery": "delivery", "deliverable": "delivery", "deliverables": "delivery", "delivery": "delivery",
              "timeline": "schedule", "schedule": "schedule", "assigned module": "assigned module", "module": "assigned module",
              "budget": "budget", "testing": "testing", "deployment": "deployment"}
ANTONYMS = [{"complete", "incomplete"}, {"delayed", "on track"}, {"active", "inactive"}, {"approved", "rejected"},
            {"complete", "in progress"}, {"on track", "at risk"}]
MULTI_VALUED = {"works_on", "uses", "depends_on"}
ATTR_SYNONYMS = {"office": "location", "base": "location", "city": "location", "lead": "manager", "manager": "manager",
                 "project manager": "manager", "owner": "owner", "deadline": "deadline", "due date": "deadline",
                 "location": "location", "status": "status", "approver": "approver", "version": "version"}
ROLE_WORDS = {"manager", "developer", "client", "hr", "admin", "engineer", "lead", "director", "employee", "customer",
              "vendor", "auditor", "analyst", "tester", "architect", "stakeholder"}
EXEC_ROLES = r"CEO|CTO|CFO|COO|CISO"

TYPED = (r"(?:Server|Employee|Project|Task|Team|Department|Service|Database|Vendor|Client|Contract|Repo|Cluster|Application|App)"
         r"\s+[A-Z0-9][\w\-]*")
POLICY = r"(?:[A-Z][\w]*\s+){1,4}Policy"
PERSON = r"[A-Z][a-zA-Z\.]*(?:\s+[A-Z][a-zA-Z\.]*){0,2}"
ENT_ANY = f"(?:{TYPED}|{POLICY}|{PERSON})"
CITY = r"[A-Z][\w]+(?:\s+[A-Z][\w]+)?"


def E(name: str, base: str = ENT_ANY) -> str:
    return f"(?P<{name}>{base})"


def V(words: str) -> str:
    return f"(?i:{words})"


def TV(p: str, tech_required: bool = False) -> str:
    tech = rf"(?P<{p}t>[A-Z][\w.+#-]*)\s*"
    tech = tech if tech_required else f"(?:{tech})?"
    return tech + rf"(?:v|(?i:version)\s*)?(?P<{p}v>\d+(?:\.\d+)*)"


@dataclass
class ExtractedFact:
    entity: str
    entity_type: str
    attribute: str
    attribute_label: str
    value: str | None
    old_value: str | None = None
    event_type: str | None = None
    evidence_type: str = "statement"     # statement|explicit_update|correction|claim|structured|inferred
    scope: str | None = None
    permanence: str | None = None
    mode: str | None = None
    speaker: str | None = None
    speaker_role: str | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    date_precision: str | None = None
    date_notes: list[str] = field(default_factory=list)
    relations: list[tuple[str, str, str]] = field(default_factory=list)  # (rel_type, src_name, dst_name)
    end_validity: bool = False
    change_claimed: bool = False
    extraction_confidence: float = 0.85
    rule: str = ""
    excerpt: str = ""
    method: str = "rules"

    def to_dict(self) -> dict:
        d = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in self.__dict__.items()}
        return d


def infer_type(name: str) -> str:
    n = name.strip().lower()
    first = n.split(" ")[0]
    if n in {"ceo", "cto", "cfo", "coo", "ciso"}:
        return "role"
    if first in ("server", "service", "database", "cluster", "repo", "application", "app"):
        return "server" if first == "server" else "system"
    if first == "employee":
        return "employee"
    if first == "project":
        return "project"
    if first == "task":
        return "task"
    if first in ("team", "department"):
        return "team"
    if n.endswith("policy"):
        return "policy"
    if re.search(r"\b(migration|upgrade|rollout|approval|release|launch|audit|deployment|decision)\b", n):
        return "event"
    if first in ("vendor", "client", "contract"):
        return "external"
    if re.fullmatch(r"[a-z][\w.+#-]*", n) and name[0].isupper():
        return "technology"
    return "person"


def norm_value(v: str | None) -> str:
    if v is None:
        return ""
    v = v.strip().lower().rstrip(".")
    v = re.sub(r"\s+", " ", v)
    return STATUS_NORM.get(v, v)


def to_date(y: int, m: int, d: int = 1) -> datetime | None:
    try:
        return datetime(y, m, d)
    except ValueError:
        return None


@dataclass
class DateMention:
    date: datetime
    precision: str
    prep: str
    year_inferred: bool
    text: str
    span: tuple[int, int]


def find_dates(text: str, ref: datetime) -> list[DateMention]:
    out: list[DateMention] = []
    for m in DATE_RE.finditer(text):
        prep = (m.group("prep") or "").strip().lower()
        year_inf = False
        if m.group("iy"):
            dt, prec = to_date(int(m.group("iy")), int(m.group("im")), int(m.group("id"))), "day"
        elif m.group("m"):
            y = m.group("y"); year_inf = y is None
            dt, prec = to_date(int(y) if y else ref.year, MONTHS[m.group("m")[:3].lower()], int(m.group("d"))), "day"
        elif m.group("m2"):
            y = m.group("y2"); year_inf = y is None
            dt, prec = to_date(int(y) if y else ref.year, MONTHS[m.group("m2")[:3].lower()], int(m.group("d2"))), "day"
        else:
            if not prep and m.start() != 0:      # bare month names mid-sentence are too ambiguous ("May", "March")
                continue
            y = m.group("y3"); year_inf = y is None
            dt, prec = to_date(int(y) if y else ref.year, MONTHS[m.group("m3")[:3].lower()], 1), "month"
        if dt:
            out.append(DateMention(dt, prec, prep, year_inf, m.group(0).strip(), m.span()))
    return out


def label_for(attr: str) -> str:
    return attr.replace("_", " ").capitalize()


class _Rule:
    def __init__(self, name: str, pattern: str, handler):
        self.name, self.rx, self.handler = name, re.compile(pattern), handler


def _tv_attr(tech: str | None) -> tuple[str, str]:
    if tech:
        return f"{tech.lower()}_version", f"{tech} version"
    return "version", "Version"


def _ver_fact(m, ent_group="ent", old=None, explicit=False, event=None, rule="") -> ExtractedFact | None:
    tech = m.groupdict().get("newt") or m.groupdict().get("t") or (m.groupdict().get("oldt") if old else None)
    ver = m.groupdict().get("newv") or m.groupdict().get("v")
    if not ver:
        return None
    attr, label = _tv_attr(tech)
    name = m.group(ent_group).strip()
    rels = [("USES", name, tech)] if tech and attr != "version" else []
    return ExtractedFact(name, infer_type(name), attr, label, ver, old_value=m.groupdict().get("oldv") or old,
                         evidence_type="explicit_update" if explicit else "statement",
                         event_type=event, relations=rels, rule=rule, extraction_confidence=0.92 if explicit else 0.88)


def _mig_from_to(m): return _ver_fact(m, explicit=True, event="migration", rule="migrate_from_to")
def _mig_to(m): return _ver_fact(m, explicit=True, event="migration", rule="migrate_to")
def _uses_ver(m): return _ver_fact(m, rule="uses_version")


def _version_of(m):
    tech, ver, name = m.group("tech"), m.group("ver"), m.group("ent").strip()
    attr, label = _tv_attr(tech)
    return ExtractedFact(name, infer_type(name), attr, label, ver, rule="version_of",
                         relations=[("USES", name, tech.capitalize())], extraction_confidence=0.86)


def _version_at(m):
    name = m.group("ent").strip()
    return ExtractedFact(name, infer_type(name), "version", "Version", m.group("ver"), rule="version_at", extraction_confidence=0.85)


def _no_longer(m):
    name = m.group("ent").strip()
    tech, ver = m.groupdict().get("t"), m.group("v")
    attr, label = _tv_attr(tech)
    return ExtractedFact(name, infer_type(name), attr, label, ver, end_validity=True, evidence_type="explicit_update",
                         rule="no_longer_uses", extraction_confidence=0.85)


def _no_longer_works_on(m):
    emp, proj = m.group("ent").strip(), m.group("obj").strip()
    return ExtractedFact(emp, infer_type(emp), "works_on", "Works on", proj, end_validity=True,
                         evidence_type="explicit_update", rule="no_longer_works_on", extraction_confidence=0.85)


def _relocate(m):
    name = m.group("ent").strip()
    return ExtractedFact(name, infer_type(name), "location", "Location", m.group("new"), old_value=m.groupdict().get("old"),
                         evidence_type="explicit_update", event_type="relocation", rule="relocate", extraction_confidence=0.88)


def _modifiers(text: str):
    t = text.lower()
    perm = "permanent" if re.search(r"\bpermanent(ly)?\b", t) else None
    if re.search(r"\b(temporar(y|ily)|for now|interim|on secondment|on a temporary basis)\b", t):
        perm = "temporary"
    mode = "remote" if re.search(r"\b(remote(ly)?|work from home|wfh)\b", t) else None
    return perm, mode


def _location(m):
    name = m.group("ent").strip()
    perm, mode = _modifiers(m.group("pre") + " " + m.group("kw") + " " + m.group("mid"))
    return ExtractedFact(name, infer_type(name), "location", "Location", m.group("city"), permanence=perm, mode=mode,
                         rule="location", extraction_confidence=0.85)


def _manages(m):
    mgr, ent = m.group("mgr").strip(), m.group("ent").strip()
    return ExtractedFact(ent, infer_type(ent), "manager", "Manager", mgr, rule="manages",
                         relations=[("MANAGES", mgr, ent)], extraction_confidence=0.88)


def _appointed(m):
    mgr, ent = m.group("mgr").strip(), m.group("ent").strip()
    attr = "owner" if m.group("r").lower() == "owner" else "manager"
    return ExtractedFact(ent, infer_type(ent), attr, label_for(attr), mgr, evidence_type="explicit_update", rule="appointed",
                         relations=[("MANAGES", mgr, ent)], extraction_confidence=0.88)


def _manager_is(m):
    mgr, ent = m.group("mgr").strip(), m.group("ent").strip()
    attr = "owner" if m.group("r").lower() == "owner" else "manager"
    upd = bool(re.search(r"now|changed", m.group("verb"), re.I))
    return ExtractedFact(ent, infer_type(ent), attr, label_for(attr), mgr, rule="manager_is",
                         evidence_type="explicit_update" if upd else "statement",
                         relations=[("MANAGES", mgr, ent)], extraction_confidence=0.86)


def _works_on(m):
    emp, ent = m.group("emp").strip(), m.group("ent").strip()
    return ExtractedFact(emp, infer_type(emp), "works_on", "Works on", ent, rule="works_on",
                         relations=[("WORKS_ON", emp, ent)], extraction_confidence=0.88)


def _part_of(m):
    task, proj = m.group("task").strip(), m.group("proj").strip()
    return ExtractedFact(task, infer_type(task), "belongs_to", "Belongs to", proj, rule="part_of",
                         relations=[("PART_OF", task, proj)], extraction_confidence=0.88)


def _depends(m):
    ent, obj = m.group("ent").strip(), m.group("obj").strip()
    return ExtractedFact(ent, infer_type(ent), "depends_on", "Depends on", obj, rule="depends_on",
                         relations=[("DEPENDS_ON", ent, obj)], extraction_confidence=0.86)


def _uses(m):
    ent, obj = m.group("ent").strip(), m.group("obj").strip()
    return ExtractedFact(ent, infer_type(ent), "uses", "Uses", obj, rule="uses", relations=[("USES", ent, obj)],
                         extraction_confidence=0.84)


def _exec(m):
    role = m.group("role").upper()
    person = m.group("person").strip()
    verb = m.group("verb").lower()
    upd = bool(re.search(r"now|become|changed to|replaced by|became|appointed", verb))
    return ExtractedFact(role, "role", "holder", "Holder", person, evidence_type="explicit_update" if upd else "statement",
                         event_type="role_change" if upd else None, rule="exec_role", extraction_confidence=0.86)


def _exec_rev(m):
    role, person = m.group("role").upper(), m.group("person").strip()
    return ExtractedFact(role, "role", "holder", "Holder", person, evidence_type="explicit_update", event_type="role_change",
                         rule="exec_role_rev", extraction_confidence=0.84)


def _change_claim(m):
    role = m.group("role").upper()
    return ExtractedFact(role, "role", "holder", "Holder", None, evidence_type="claim", change_claimed=True,
                         event_type="role_change", rule="change_claim", extraction_confidence=0.6)


def _approved_by(m):
    ent, person = m.group("ent").strip(), m.group("person").strip()
    return ExtractedFact(_clean_event(ent), infer_type(ent), "approver", "Approver", person, rule="approved_by",
                         extraction_confidence=0.86)


def _clean_event(name: str) -> str:
    name = re.sub(r"^(the|a|an)\s+", "", name.strip(), flags=re.I).strip()
    return name[:1].upper() + name[1:] if name and name[0].islower() else name


def _event_status(m):
    evt, st = _clean_event(m.group("evt")), m.group("st").lower()
    kind = re.search(r"(migration|upgrade|rollout|approval|release|launch|audit|deployment|decision)", evt, re.I).group(1).lower()
    return ExtractedFact(evt, "event", "status", "Status", STATUS_NORM.get(st, st), event_type=kind, scope="lifecycle",
                         rule="event_status", extraction_confidence=0.86)


def _scoped_status(m):
    scope_raw = re.sub(r"^(my|the|her|his|our)\s+", "", m.group("scope").strip(), flags=re.I).lower()
    scope = SCOPE_NORM.get(scope_raw, scope_raw)
    ent, st = m.group("ent").strip(), norm_value(m.group("st"))
    return ExtractedFact(ent, infer_type(ent), "status", "Status", st, scope=scope, rule="scoped_status",
                         extraction_confidence=0.86)


def _status(m):
    ent, st = m.group("ent").strip(), norm_value(m.group("st"))
    return ExtractedFact(ent, infer_type(ent), "status", "Status", st, scope=STATUS_SCOPE.get(st, "lifecycle"),
                         rule="status", extraction_confidence=0.85)


def _attr_of(m):
    ent = m.group("ent").strip()
    attr_raw = m.group("attr").strip().lower()
    attr = ATTR_SYNONYMS.get(attr_raw, attr_raw.replace(" ", "_"))
    val = (m.groupdict().get("val") or "").strip().rstrip(".")
    return ExtractedFact(ent, infer_type(ent), attr, label_for(attr), val or None, rule="attr_of", extraction_confidence=0.75)


def _deadline(m):
    ent = m.group("ent").strip()
    return ExtractedFact(ent, infer_type(ent), "deadline", "Deadline", None, rule="deadline", extraction_confidence=0.85)


_E = E("ent")
RULES: list[_Rule] = [
    _Rule("no_longer_uses", rf"{_E}\s+{V('(?:no longer|does not|doesn.t|has stopped|stopped) (?:uses|using|runs|running|run|use|on)')}\s+" + TV("", False).replace("(?P<t>", "(?P<t>"), _no_longer),
    _Rule("no_longer_works_on", rf"{_E}\s+{V('no longer (?:works on|working on|assigned to)')}\s+{E('obj')}", _no_longer_works_on),
    _Rule("migrate_from_to", rf"{V('(?:migrated|upgraded|moved|switched|changed|updated|downgraded)')}\s+{_E}\s+{V('from')}\s+{TV('old')}\s+{V('to')}\s+{TV('new')}", _mig_from_to),
    _Rule("migrate_from_to_passive", rf"{_E}\s+(?:{V('(?:was|were|has been|is)')}\s+)?{V('(?:migrated|upgraded|moved|switched|changed|updated|downgraded)')}\s+{V('from')}\s+{TV('old')}\s+{V('to')}\s+{TV('new')}", _mig_from_to),
    _Rule("migrate_to_active", rf"{V('(?:migrated|upgraded|moved|switched|updated|downgraded)')}\s+{_E}\s+{V('to')}\s+{TV('new', True)}", _mig_to),
    _Rule("migrate_to_passive", rf"{_E}\s+(?:{V('(?:was|were|has been|have been|got|is being)')}\s+)?{V('(?:migrated|upgraded|moved|switched|updated|downgraded)')}\s+{V('to')}\s+{TV('new')}", _mig_to),
    _Rule("version_of", rf"{V('(?:the )?')}(?P<tech>[A-Za-z][\w.+#-]*)\s+{V('version')}\s+{V('(?:of|for|on)')}\s+{_E}\s+{V('(?:is|was)')}\s+(?:v)?(?P<ver>\d+(?:\.\d+)*)", _version_of),
    _Rule("version_of_poss", rf"{_E}'s\s+(?P<tech>[A-Za-z][\w.+#-]*)\s+{V('version')}\s+{V('(?:is|was)')}\s+(?:v)?(?P<ver>\d+(?:\.\d+)*)", _version_of),
    _Rule("uses_version", rf"{_E}\s+(?:{V('(?:currently|still|now)')}\s+)?{V('(?:uses|is using|runs|is running|was running|ran|used|was using|runs on|is running on|is on|was on|operates on|is built on)')}\s+{TV('', True)}", _uses_ver),
    _Rule("version_at", rf"{_E}\s+{V('(?:is at|is on|is now at|is now on|is|was|has)')}\s+{V('(?:version|v)')}\s*(?P<ver>\d+(?:\.\d+)*)", _version_at),
    _Rule("relocate", rf"{_E}\s+(?:{V('(?:has|was|were|is)')}\s+)?{V('(?:relocated|moved|transferred|shifted)')}\s+(?:{V('from')}\s+(?P<old>{CITY})\s+)?{V('to')}\s+(?P<new>{CITY})", _relocate),
    _Rule("works_on", rf"{E('emp')}\s+(?:{V('(?:is|was|has been|now|currently)')}\s+)*{V('(?:works on|working on|assigned to|contributes to)')}\s+{_E}", _works_on),
    _Rule("location", rf"{_E}\b(?P<pre>[^.,;]*?)\b(?P<kw>{V('(?:works|working|is based|are based|based|is located|located|stationed|sits)')})\b(?P<mid>[^.,;]*?)\b{V('(?:in|at|from|out of)')}\s+(?P<city>{CITY})", _location),
    _Rule("part_of", rf"{E('task', TYPED)}\s+{V('(?:is part of|belongs to|is under|is a task of)')}\s+{E('proj', TYPED)}", _part_of),
    _Rule("manages", rf"{E('mgr')}\s+(?:{V('(?:now|currently)')}\s+)?{V('(?:manages|leads|owns|heads|is managing|is leading)')}\s+{E('ent', TYPED)}", _manages),
    _Rule("managed_by", rf"{_E}\s+{V('(?:is|was|has been)')}\s+{V('(?:managed|led|owned|headed)')}\s+by\s+{E('mgr')}", lambda m: _manages(m)),
    _Rule("appointed", rf"{E('mgr')}\s+{V('(?:is now|has become|was appointed|has been appointed|became)')}\s+{V('(?:the )?(?:new )?')}(?P<r>{V('manager|lead|owner')})\s+{V('(?:of|for)')}\s+{_E}", _appointed),
    _Rule("manager_is", rf"{V('(?:the )?')}(?P<r>{V('manager|lead|owner')})\s+{V('(?:of|for)')}\s+{_E}\s+(?P<verb>{V('(?:is now|has changed to|is|was|will be)')})\s+{E('mgr')}", _manager_is),
    _Rule("exec_role", rf"{V('(?:the )?')}(?P<role>{EXEC_ROLES})(?:\s+{V('of')}\s+[A-Z]\w+)?\s+(?P<verb>{V('(?:is now|has become|has changed to|has been replaced by|was replaced by|has been appointed as|became|will be|is)')})\s+{E('person')}", _exec),
    _Rule("exec_role_rev", rf"{E('person')}\s+{V('(?:is now|has become|has been appointed|was appointed|became|is)')}\s+{V('(?:the )?(?:new )?')}(?P<role>{EXEC_ROLES})\b", _exec_rev),
    _Rule("change_claim", rf"{V('(?:the )?')}(?P<role>{EXEC_ROLES})\s+{V('(?:has changed|was changed|has been replaced|has been changed)')}", _change_claim),
    _Rule("approved_by", rf"{V('(?:the )?')}(?P<ent>(?:[A-Za-z][\w\-]*\s+){{0,4}}?{V('(?:migration|upgrade|rollout|approval|release|launch|audit|deployment|decision)')}(?:\s+{V('(?:to|of|for)')}\s+(?:[A-Za-z][\w\-.]*\s+){{1,3}}?)?|{ENT_ANY})\s*{V('(?:was|were|has been|is)')}\s+{V('(?:approved|signed off|authori[sz]ed)')}\s+by\s+{E('person')}", _approved_by),
    _Rule("event_status", rf"{V('(?:the )?')}(?P<evt>(?:[A-Za-z][\w\-]*\s+){{0,4}}?{V('(?:migration|upgrade|rollout|approval|release|launch|audit|deployment|decision)')}(?:\s+{V('(?:to|of|for)')}\s+(?:[A-Za-z][\w\-.]*\s+){{1,3}}?)?)\s*(?:{V('(?:was|were|has been|is)')}\s+)(?P<st>{V('(?:completed|finished|started|approved|cancelled|canceled|delayed|postponed|scheduled|rolled out)')})", _event_status),
    _Rule("scoped_status", rf"(?P<scope>(?:{V('(?:my|the|her|his|our)')}\s+)?{V('(?:assigned module|module|overall delivery|deliverables?|delivery|schedule|timeline|budget|testing|deployment)')})\s+{V('(?:in|of|for|on)')}\s+{_E}\s+{V('(?:is|are|was|has been|have been)')}\s+(?:{V('now')}\s+)?(?P<st>{V(STATUS_WORDS)})\b", _scoped_status),
    _Rule("scoped_status_after", rf"{_E}\s+(?P<scope>{V('(?:overall delivery|delivery|schedule|timeline|budget)')})\s+{V('(?:is|has been)')}\s+(?P<st>{V(STATUS_WORDS)})\b", _scoped_status),
    _Rule("status", rf"{_E}\s+{V('(?:is|are|was|has been|have been|has officially been|is now|is currently|remains|has now been)')}\s+(?:{V('(?:officially|now|currently|fully)')}\s+)?(?P<st>{V(STATUS_WORDS)})\b", _status),
    _Rule("depends_on", rf"{_E}\s+{V('(?:depends on|relies on|is dependent on)')}\s+{E('obj', '(?:' + TYPED + r'|[A-Z][\w.+#-]*(?:\s+[A-Z][\w.+#-]*){0,2})')}", _depends),
    _Rule("uses", rf"{_E}\s+{V('(?:uses|is using|runs on|is built on)')}\s+{E('obj', r'[A-Z][\w.+#-]*(?:\s+[A-Z][\w.+#-]*){0,2}')}", _uses),
    _Rule("deadline", rf"{_E}\s+(?:{V('(?:is|was|will be)')}\s+)?{V('(?:due|expected|scheduled|deadline|to be delivered|to be completed)')}\s*$", _deadline),
    _Rule("attr_of", rf"{V('(?:the )?')}(?P<attr>[a-z][a-z ]{{1,30}}?)\s+{V('(?:of|for)')}\s+{_E}\s+{V('(?:is|was|will be|has been set to)')}\s*(?P<val>[^.]*)", _attr_of),
    _Rule("attr_poss", rf"{_E}'s\s+(?P<attr>[a-z][a-z ]{{1,30}}?)\s+{V('(?:is|was)')}\s*(?P<val>[^.]*)", _attr_of),
]

SPEAKER_RX = re.compile(r"^(?:(?i:according to)\s+(?P<spk2>[^,:]{1,60}?)[,:]\s*|(?P<spk>(?i:the\s+)?[A-Za-z][A-Za-z .'\-]{0,40}?)\s*(?:\([^)]{1,40}\))?\s*(?i:says|said|reports|reported|states|stated|claims|claimed|mentioned|confirmed|confirms|notes)\s*(?i:that)?[:,]?\s+)(?P<body>.+)$", re.S)
CORRECTION_RX = re.compile(r"^\s*(?i:correction|corrected|errata|actually|to correct (?:the )?record)\b[:,\-– ]*")
NOT_RX = re.compile(r",?\s+(?i:not|rather than|instead of)\s+(?:[A-Z][\w.+#-]*\s*)?(?P<old>\d+(?:\.\d+)*)")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(])|\n+")


def split_sentences(text: str) -> list[str]:
    parts = []
    for chunk in SENT_SPLIT.split(text.strip()):
        chunk = chunk.strip()
        if chunk:
            parts.append(chunk)
    return parts


def _strip_dates(sentence: str, mentions: list[DateMention]) -> str:
    s = sentence
    for dm in sorted(mentions, key=lambda d: d.span[0], reverse=True):
        s = s[:dm.span[0]] + s[dm.span[1]:]
    s = LEADING_MONTH.sub("", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"^[\s,;:]+|[\s,;:]+$", "", s)
    return s


def extract_sentence(sentence: str, ref: datetime) -> ExtractedFact | None:
    original = sentence.strip()
    body = original.rstrip(" .!?")
    speaker = role = None
    msp = SPEAKER_RX.match(body)
    if msp:
        spk = (msp.group("spk") or msp.group("spk2") or "").strip()
        spk_l = re.sub(r"^the\s+", "", spk, flags=re.I).lower()
        if spk_l in ROLE_WORDS or (msp.group("spk2") and spk_l):
            role = spk_l if spk_l in ROLE_WORDS else None
            speaker = spk
            body = msp.group("body")
        elif re.match(r"^[A-Z][a-z]+(\s+[A-Z][a-z]+)?$", spk) and re.search(r"\b(says|said|reports|states|claims)\b", body, re.I):
            speaker, body = spk, msp.group("body")
    correction = bool(CORRECTION_RX.match(body))
    body = CORRECTION_RX.sub("", body)
    old_from_not = None
    mnot = NOT_RX.search(body)
    if mnot:
        old_from_not = mnot.group("old")
        body = NOT_RX.sub("", body)
    body = body.strip()
    if re.match(r"^[a-z]", body):
        body = body[0].upper() + body[1:]
    dates = find_dates(body, ref)
    stripped = _strip_dates(body, dates)
    if re.match(r"^[a-z]", stripped):
        stripped = stripped[0].upper() + stripped[1:]
    for rule in RULES:
        m = rule.rx.search(stripped)
        if not m:
            continue
        fact = rule.handler(m)
        if fact is None:
            continue
        fact.rule = fact.rule or rule.name
        fact.speaker, fact.speaker_role, fact.excerpt = speaker, role, original
        if correction:
            fact.evidence_type = "correction"
            fact.extraction_confidence = min(fact.extraction_confidence, 0.9)
        if old_from_not and not fact.old_value:
            fact.old_value = old_from_not
        _apply_dates(fact, dates, ref)
        if fact.attribute in ("deadline",) and fact.value is None:
            dl = [d for d in dates if d.prep in ("on", "by", "for", "") or True]
            if dl:
                fact.value = dl[0].date.date().isoformat()
                fact.valid_from = None
                fact.date_notes = [n for n in fact.date_notes if "valid_from" not in n]
        if fact.attribute_label == "":
            fact.attribute_label = label_for(fact.attribute)
        return fact
    return None


def _apply_dates(fact: ExtractedFact, dates: list[DateMention], ref: datetime) -> None:
    for dm in dates:
        if dm.prep in ("until", "till") or (dm.prep == "by" and fact.permanence == "temporary"):
            fact.valid_to = dm.date
            fact.date_notes.append(f"valid_to taken from '{dm.text}'")
        elif fact.valid_from is None:
            fact.valid_from = dm.date
            fact.date_precision = dm.precision
            fact.date_notes.append(f"valid_from taken from '{dm.text}'")
        if dm.precision == "month":
            fact.date_notes.append("month-only date: day unknown, 1st used for ordering only")
        if dm.year_inferred:
            fact.date_notes.append(f"year not stated in '{dm.text}': assumed {ref.year} from the observation date")
            fact.extraction_confidence = round(max(0.3, fact.extraction_confidence - 0.1), 2)
    if fact.valid_to and fact.permanence is None and fact.valid_from is None and fact.attribute == "location":
        fact.permanence = "temporary"


def extract_facts(text: str, ref: datetime | None = None) -> tuple[list[ExtractedFact], list[str]]:
    """Returns (facts, unparsed_sentences). Unparsed sentences are reported, never silently invented."""
    ref = ref or utcnow()
    facts, unparsed = [], []
    for s in split_sentences(text):
        f = extract_sentence(s, ref)
        (facts if f else unparsed).append(f if f else s)
    return facts, unparsed
