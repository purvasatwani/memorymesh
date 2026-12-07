"""Embedding abstraction. Default backend: stateless hashing vectorizer (word + char n-grams) with
cosine similarity - deterministic, no model download, nothing persisted (so deletion needs no index
cleanup). Optional backend: sentence-transformers if installed and EMBEDDING_BACKEND is set."""
from __future__ import annotations
import re
from functools import lru_cache
import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer
from ..config import get_settings

_word = HashingVectorizer(n_features=2**14, analyzer="word", ngram_range=(1, 2), alternate_sign=False, norm="l2")
_char = HashingVectorizer(n_features=2**14, analyzer="char_wb", ngram_range=(3, 4), alternate_sign=False, norm="l2")
_st_model = None


def _st():
    global _st_model
    if _st_model is None:
        from sentence_transformers import SentenceTransformer  # optional dependency
        _st_model = SentenceTransformer("all-MiniLM-L6-v2")
    return _st_model


def backend_name() -> str:
    if get_settings().embedding_backend == "sentence-transformers":
        try:
            _st()
            return "sentence-transformers/all-MiniLM-L6-v2"
        except Exception:
            return "hashing (sentence-transformers unavailable)"
    return "hashing-vectorizer (lexical, not neural)"


def embed(texts: list[str]) -> np.ndarray:
    if get_settings().embedding_backend == "sentence-transformers":
        try:
            return np.asarray(_st().encode(texts, normalize_embeddings=True))
        except Exception:
            pass
    w = _word.transform(texts).toarray()
    c = _char.transform(texts).toarray()
    v = np.hstack([w, c])
    n = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.where(n == 0, 1, n)


def similarity(a: str, b: str) -> float:
    if not a.strip() or not b.strip():
        return 0.0
    m = embed([a, b])
    return float(np.clip(m[0] @ m[1], 0, 1))


def rank(query: str, docs: list[str]) -> list[float]:
    if not docs:
        return []
    m = embed([query] + docs)
    return [float(x) for x in (m[1:] @ m[0])]


ALIASES = {"bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata", "gurgaon": "gurugram", "poona": "pune"}


def value_equivalent(a: str, b: str) -> bool:
    """Same value after normalisation (case, punctuation, known city aliases) or the shorter value is a whole-token
    prefix of the longer ('Bengaluru' vs 'Bengaluru, India'). Deliberately NO fuzzy matching: 'Project X' vs 'Project Y',
    'Server A' vs 'Server B' and '3.12' vs '3.12.1' must stay different."""
    na, nb = _norm(a), _norm(b)
    if na == nb:
        return True
    ta, tb = na.split(), nb.split()
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(short) < len(long_) and long_[:len(short)] == short and not re.search(r"\d", na + nb):
        return True
    return False


def _norm(v: str) -> str:
    v = re.sub(r"[^\w\. ]", " ", v.lower())
    v = re.sub(r"\s+", " ", v).strip()
    return " ".join(ALIASES.get(t, t) for t in v.split())
