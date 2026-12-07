# MemoryMesh X: conflict-aware long-term AI memory (SNH-AI-03)

*An AI that remembers, questions, verifies and evolves its knowledge.*

Most AI memory is **store → retrieve → generate**. MemoryMesh X puts a **decision engine** in front of storage: every new statement is
parsed, matched to an entity and attribute, compared with what is known, and resolved as
`CREATE · REPLACE · MODIFY · COEXIST · REJECT · PENDING_VERIFICATION` with a written explanation. History is never deleted.

## What was built, and how far it is verified

| Area | Status |
|---|---|
| FastAPI backend, 14-table schema, Alembic migration | Built. **Tested on SQLite and on a real PostgreSQL 16** (migration + 19 API tests pass on both) |
| Decision engine, conflict classes, bitemporal history, provenance, confidence, graph, impact, gaps, injection detection, lifecycle/forgetting | Built and covered by tests + 11 demo scenarios |
| React/TS/Tailwind UI (all 9 requested pages + Add information, Demo, Evaluation) | Built; type-checked, production-built, and driven end-to-end in headless Chromium (demo session → run scenarios → every page) |
| Evaluation harness | Real measured numbers in `backend/evaluation/report.json` (see caveats below) |
| **Public deployment (Vercel / Render / Neon)** | **NOT done.** It needs your accounts. Config is ready; follow `docs/DEPLOYMENT.md` |
| Docker build / docker-compose | Files written, **not executed** (no Docker in the build sandbox) |
| LLM extraction (Anthropic) | Code path exists, **untested** (no API key). Default is deterministic rules and the UI says so |
| Sentence-Transformers | Optional switch; **default is a lexical hashing embedder**, not a neural model |

## Run locally

```bash
# backend (SQLite by default)
cd backend && pip install -r requirements.txt
uvicorn app.main:app --reload            # http://localhost:8000  (Swagger: /api/docs)

# frontend dev server (proxies /api to :8000)
cd frontend && npm install && npm run dev   # http://localhost:5173
# or build once and let the API serve it: npm run build  -> open http://localhost:8000
```
Click **Try the demo** on the login page: it creates an isolated sandbox org with sample data.

```bash
cd backend && pytest -q                          # 19 tests
python -m evaluation.run_eval                    # regenerates evaluation/report.json
docker compose up --build                        # Postgres + app (untested in the build sandbox)
```

## How decisions are made (all rule-based, reproducible)

1. **Extract** (`services/extraction.py`): ordered regex rules → entity, attribute, value, old value, context (scope / permanent-temporary / remote / speaker role), dates. Missing fields stay `unknown`. A date without a year gets a **flagged** assumed year.
2. **Resolve entity + attribute** (`entities.py`): canonical keys, aliases, order-insensitive tokens; no fuzzy merging of `Server A`/`Server B`.
3. **Compare** with existing memories in the same *lineage* (entity + attribute + context). Different context (permanent vs temporary, remote, scope, perspective) ⇒ **COEXIST**, not contradiction.
4. **Decide** (`services/pipeline.py`):
   - same fact again → `MODIFY / CORROBORATE` (no duplicate row, confidence rises, source added)
   - explicit update ("migrated", "relocated") whose stated old value matches → `REPLACE` (old row becomes historical)
   - explicit correction → `MODIFY / CORRECT` (wrong belief kept, marked *corrected*)
   - older fact arriving late → `COEXIST / BACKFILL_HISTORICAL` (no overlap in valid time)
   - plain contradiction, comparable trust → `PENDING_VERIFICATION` (human review)
   - weak anonymous source vs strong memory → `REJECT` (kept only for audit)
   - sensitive attribute from untrusted source, embedded instructions, or high-impact change (e.g. "discontinued" with medium+ impact) → `PENDING_VERIFICATION`
5. **Apply atomically** (single DB transaction), write version rows, conflicts, decision log, audit log, refresh confidence.

**Confidence (0–100)** = `100·(0.35·source + 0.25·evidence + 0.10·recency + 0.15·corroboration + 0.15·completeness) − contradiction_penalty`.
It is an explainable **heuristic, not a calibrated probability**; parse confidence is stored separately; every change is logged with the component deltas.

**Bitemporal model**: valid time (`valid_from/valid_to`) and transaction time (`recorded_at/accepted_at/superseded_at/valid_to_history`).
The Time Machine answers both *"what was true on 1 March"* and *"what did we believe on 1 March"*.

**Security**: JWT auth, bcrypt, roles (admin/analyst/viewer), org isolation on every query (cross-org access returns 404), upload whitelist + size + magic-byte checks (parsed in memory), rate limiting on public endpoints, consistent error envelope, no secrets in code, injection rules INJ-001…007 (instructions in data are flagged, never executed, and force review).

## Evaluation: read the caveats

`backend/evaluation/report.json` (also shown on the Evaluation page) is produced by running the real engine on a labelled set.
**The labelled set is small (~15–27 cases per metric) and was written by the developers alongside the rules**, so treat it as regression evidence, not an
independent benchmark; real-world accuracy will be lower. During evaluation it exposed two real bugs (a fuzzy matcher treated `Project X`/`Project Y` as duplicates; corrections lost
their start time), which were fixed; a city-alias table (Bangalore↔Bengaluru) was added after a hard case failed. Confidence calibration is **not claimed**.
Latency numbers are in-process on SQLite, not production figures.

## Known limitations (be upfront with judges)
- Extraction handles the sentence shapes in `extraction.py` (≈30 patterns); free-form prose needs the optional LLM path (untested) or new rules.
- Entity names must look like `Server A`, `Project X`, `Priya Nair`, `Remote Work Policy`; pronouns/coreference are not resolved.
- Conflicts between two *pending* claims are not linked to each other.
- `pgvector` is not used: similarity is computed on demand, nothing is persisted, so deletion leaves no stale index.
- Graph uses NetworkX behind a `GraphStore` interface; a Neo4j implementation is **not** written.
- Public registration is open (rate-limited); demo sandboxes are purged after 24 h.

Docs: `docs/ARCHITECTURE.md` · `docs/DEPLOYMENT.md` (step-by-step + checklist) · `docs/VIVA.md` (module-by-module explanation).
