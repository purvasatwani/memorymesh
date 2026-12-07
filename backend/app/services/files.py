"""Safe file ingestion: extension whitelist, size cap, magic-byte check, in-memory parsing only (nothing is written to disk
under a user-supplied name). Document text is untrusted data; the injection scanner runs on all of it."""
from __future__ import annotations
import io
import re
import zipfile
from datetime import datetime
import pandas as pd
from .extraction import ATTR_SYNONYMS, ExtractedFact, infer_type, label_for, norm_value

ALLOWED = {".txt": "uploaded_document", ".pdf": "uploaded_document", ".docx": "uploaded_document", ".csv": "imported_csv"}


class FileError(ValueError):
    pass


def safe_name(name: str) -> str:
    base = re.split(r"[\\/]", name or "upload")[-1]
    base = re.sub(r"[^\w.\- ]", "_", base)[:120]
    return base or "upload"


def validate(name: str, data: bytes, max_mb: int) -> tuple[str, str]:
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise FileError(f"Unsupported file type '{ext}'. Allowed: {', '.join(ALLOWED)}")
    if len(data) == 0:
        raise FileError("File is empty")
    if len(data) > max_mb * 1024 * 1024:
        raise FileError(f"File exceeds {max_mb} MB limit")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise FileError("File content is not a valid PDF")
    if ext == ".docx" and not (data[:2] == b"PK" and zipfile.is_zipfile(io.BytesIO(data))):
        raise FileError("File content is not a valid DOCX")
    if ext in (".txt", ".csv"):
        if b"\x00" in data[:2048]:
            raise FileError("File looks binary, not text")
    return ext, ALLOWED[ext]


def read_text(ext: str, data: bytes) -> str:
    if ext in (".txt", ".csv"):
        return data.decode("utf-8", errors="replace")
    if ext == ".pdf":
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted:
            raise FileError("Encrypted PDFs are not supported")
        return "\n".join((p.extract_text() or "") for p in r.pages[:60])
    from docx import Document
    d = Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            parts.append(" ".join(c.text for c in row.cells))
    return "\n".join(parts)


def _dt(v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan", "NaT", "None"):
        return None
    try:
        return pd.to_datetime(v).to_pydatetime().replace(tzinfo=None)
    except Exception:
        return None


def csv_facts(raw: str) -> tuple[list[ExtractedFact], list[str], str | None]:
    """Structured CSV: columns entity, attribute, value [valid_from, valid_to, scope, context, author]. Or a 'statement'/'text' column
    (returned as text for NLP extraction)."""
    try:
        df = pd.read_csv(io.StringIO(raw), dtype=str, keep_default_na=False, nrows=2000)
    except Exception as exc:
        raise FileError(f"Could not parse CSV: {type(exc).__name__}")
    df.columns = [c.strip().lower() for c in df.columns]
    for col in ("statement", "text"):
        if col in df.columns and not {"entity", "attribute", "value"} <= set(df.columns):
            return [], [], "\n".join(s for s in df[col].astype(str) if s.strip())
    need = {"entity", "attribute", "value"}
    if not need <= set(df.columns):
        raise FileError("CSV needs columns entity, attribute, value (or a 'statement' column)")
    facts, bad = [], []
    for i, row in df.iterrows():
        ent, attr, val = row["entity"].strip(), row["attribute"].strip(), row["value"].strip()
        if not (ent and attr and val):
            bad.append(f"row {i + 2}: missing entity/attribute/value")
            continue
        a = ATTR_SYNONYMS.get(attr.lower(), re.sub(r"\s+", "_", attr.lower()))
        f = ExtractedFact(ent, infer_type(ent), a, label_for(a) if a == attr.lower() else attr, val, evidence_type="structured",
                          scope=(row.get("scope") or None), valid_from=_dt(row.get("valid_from")), valid_to=_dt(row.get("valid_to")),
                          extraction_confidence=0.95, rule="csv_row", method="csv_row", excerpt=f"row {i + 2}: {ent} | {attr} | {val}")
        perm = (row.get("context") or "").lower()
        if "temp" in perm: f.permanence = "temporary"
        elif "perm" in perm: f.permanence = "permanent"
        if "remote" in perm: f.mode = "remote"
        if f.valid_from: f.date_notes.append("valid_from from CSV column")
        if f.valid_to: f.date_notes.append("valid_to taken from CSV column")
        facts.append(f)
    return facts, bad, None
