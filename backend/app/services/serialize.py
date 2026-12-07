from __future__ import annotations
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Memory, MemorySource, Source
from .temporal import eff_start


def iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def ser_source(s: Source) -> dict:
    return {"id": s.id, "name": s.name, "source_type": s.source_type, "author": s.author, "author_role": s.author_role,
            "reliability": s.reliability, "reliability_basis": s.reliability_basis, "verification_status": s.verification_status,
            "submitted_at": iso(s.submitted_at), "excerpt": s.excerpt, "extraction_method": s.extraction_method,
            "extraction_status": s.extraction_status, "risk_flags": s.risk_flags, "simulated_time": s.simulated_time}


def ser_memory(m: Memory, db: Session | None = None, detail: bool = False) -> dict:
    d = {"id": m.id, "entity_id": m.entity_id, "entity": m.entity.name if m.entity else None, "entity_type": m.entity.entity_type if m.entity else None,
         "attribute": m.attribute, "attribute_label": m.attribute_label or m.attribute, "value": m.value, "old_value": m.old_value,
         "status": m.status, "lifecycle": m.lifecycle, "validity_uncertain": m.validity_uncertain, "confidence": m.confidence,
         "extraction_confidence": m.extraction_confidence, "evidence_type": m.evidence_type, "event_type": m.event_type,
         "scope": m.scope, "permanence": m.permanence, "mode": m.mode, "speaker": m.speaker, "speaker_role": m.speaker_role,
         "valid_from": iso(m.valid_from), "valid_to": iso(m.valid_to), "effective_start": iso(eff_start(m)), "date_precision": m.date_precision,
         "date_notes": m.date_notes, "observed_at": iso(m.observed_at), "recorded_at": iso(m.recorded_at), "accepted_at": iso(m.accepted_at),
         "superseded_at": iso(m.superseded_at), "supersedes_id": m.supersedes_id, "superseded_by_id": m.superseded_by_id,
         "source_id": m.source_id, "source_name": m.source.name if m.source else None, "source_type": m.source.source_type if m.source else None,
         "source_reliability": m.source.reliability if m.source else None, "extraction_method": m.extraction_method,
         "risk_flags": m.risk_flags, "excerpt": m.excerpt}
    if detail:
        d["confidence_breakdown"] = m.confidence_breakdown
        d["pending_plan"] = m.pending_plan
        if db is not None:
            extra = db.execute(select(MemorySource, Source).join(Source, Source.id == MemorySource.source_id).where(MemorySource.memory_id == m.id)).all()
            d["additional_sources"] = [{**ser_source(s), "role": ms.role, "excerpt_used": ms.excerpt, "added_at": iso(ms.added_at)} for ms, s in extra]
    return d
