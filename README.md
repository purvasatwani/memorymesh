# MemoryMesh X — Conflict-Aware Long-Term AI Memory

**SNH-AI-03**

*An AI that remembers, questions, verifies, and evolves its knowledge.*

MemoryMesh X is an AI memory system designed to solve a major limitation of conventional AI assistants: **they can store and retrieve information, but often struggle to manage changing, contradictory, or outdated facts.**

Instead of simply following a *store → retrieve → generate* approach, MemoryMesh X introduces a decision engine that evaluates every new statement before updating memory.

It identifies entities and attributes, compares new information with existing knowledge, detects conflicts, tracks changes over time, and makes explainable decisions.

Possible decisions include:

- `CREATE` — Store a new fact.
- `REPLACE` — Replace an outdated fact while preserving its history.
- `MODIFY` — Correct or corroborate existing information.
- `COEXIST` — Retain facts that differ because of context.
- `REJECT` — Reject an unreliable or unsuitable statement.
- `PENDING_VERIFICATION` — Request human review when a conflict cannot be safely resolved.

**Core principle:** Memory should evolve without silently losing the history of what was previously believed.

---

## 1. Key Features

### Conflict-Aware Memory
- Detects contradictions between new and existing information.
- Distinguishes genuine conflicts from context-dependent facts.
- Supports human verification for uncertain or high-impact changes.
- Preserves previous versions instead of silently overwriting them.

### Temporal Memory
- Maintains valid time and transaction time.
- Supports historical queries about what was true and what the system believed at a particular point.
- Tracks corrections, replacements, and late-arriving information.

### Entity Resolution and Provenance
- Identifies entities, attributes, and aliases.
- Tracks the source of information and its supporting evidence.
- Maintains confidence scores and decision explanations.

### Explainable Decision Engine
- Uses deterministic rules to classify incoming information.
- Records decision logs and audit history.
- Applies updates atomically through database transactions.

### Security and Data Management
- JWT-based authentication and role-based access.
- Organization-level data isolation.
- Password hashing using bcrypt.
- File upload validation and public-endpoint rate limiting.
- Detection of suspicious embedded instructions in submitted information.

### Interactive Dashboard
The React interface includes pages for:
- Dashboard
- Memory Explorer
- Conflicts
- Time Machine
- Knowledge Graph
- Provenance
- Memory Gaps
- Settings
- Evaluation
- Add Information and Demo workflows

---

## 2. System Architecture

MemoryMesh X follows a modular architecture in which incoming information passes through extraction, entity resolution, comparison, decision-making, and persistence.

```text
             USER / CLIENT
                   |
                   v
             REACT FRONTEND
                   |
                   v
             FASTAPI BACKEND
                   |
                   v
          INFORMATION EXTRACTION
          (Regex-based rules)
                   |
                   v
           ENTITY RESOLUTION
          (Entities and aliases)
                   |
                   v
          MEMORY COMPARISON
                   |
                   v
          DECISION ENGINE
                   |
        +----------+----------+
        |          |          |
        v          v          v
      CREATE    MODIFY     REPLACE
        |          |          |
        +----------+----------+
                   |
          CONFLICT HANDLING
                   |
          HUMAN VERIFICATION
             IF REQUIRED
                   |
                   v
          DATABASE TRANSACTION
                   |
        +----------+----------+
        |          |          |
        v          v          v
     MEMORY     PROVENANCE   AUDIT
     HISTORY      LOGS       LOGS
        |
        v
   DASHBOARD / TIME MACHINE /
   KNOWLEDGE GRAPH / EVALUATION
```

---

## 3. Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Database | SQLite, PostgreSQL |
| Database migrations | Alembic |
| Authentication | JWT, bcrypt |
| Graph processing | NetworkX |
| Testing | Pytest |
| Development tools | Git, GitHub, npm |

**Memory and extraction approach:** The default extraction system uses deterministic regex-based rules. A lexical hashing embedder is used by default; Sentence-Transformers is an optional alternative. Anthropic-based LLM extraction is an available code path but has not been verified with a live API key.

---

## 4. How the Decision Engine Works

Every incoming statement passes through the following stages:

1. **Extract:** Identify the entity, attribute, value, context, and relevant dates.
2. **Resolve:** Match the extracted entity with existing entities and aliases.
3. **Compare:** Compare the new information with existing memories in the same context.
4. **Classify:** Determine whether the information is new, repeated, corrected, contradictory, or context-dependent.
5. **Decide:** Select an appropriate action such as CREATE, REPLACE, MODIFY, COEXIST, REJECT, or PENDING_VERIFICATION.
6. **Persist:** Apply the decision in a database transaction and record the relevant history, provenance, and audit information.

### Example

Suppose the system stores:

`User works at Company A.`

Later, it receives:

`User has moved to Company B.`

The decision engine checks whether this is an explicit update. If the old value matches the existing memory, it can replace the current fact while preserving Company A as historical information.

If it receives:

`User works remotely on Mondays.`

This does not necessarily contradict the original fact. The system can retain both statements because they describe different attributes or contexts.

---

## 5. Temporal Memory and Confidence

### Bitemporal Data Model

MemoryMesh X maintains two different timelines:

- **Valid time:** When a fact was true in the real world.
- **Transaction time:** When the system recorded or accepted that fact.

This enables two types of historical questions:

- What was actually true on a particular date?
- What did the system believe on that date?

### Confidence Scoring

The system calculates an explainable heuristic confidence score using:

`Confidence = 100 × (0.35 × Source + 0.25 × Evidence + 0.10 × Recency + 0.15 × Corroboration + 0.15 × Completeness) − Contradiction Penalty`

This is a heuristic score, **not a statistically calibrated probability**. Parsing confidence is maintained separately, and changes are recorded with their component-level explanations.

---

## 6. Evaluation and Testing

The project includes an evaluation harness and a generated report:

`backend/evaluation/report.json`

The evaluation covers areas including:

- Entity extraction
- Duplicate detection
- Contradiction detection
- Decision accuracy
- Temporal retrieval
- Provenance tracking
- Demo scenarios

The evaluation report includes measured results from the project's test cases.

**Evaluation limitations:**
- The labelled dataset is small, with approximately 15–27 cases per metric.
- The test cases were created by the developers alongside the system's rules.
- Results should be interpreted as regression evidence, not as an independent benchmark of real-world accuracy.
- Latency measurements were collected in-process using SQLite and are not production performance figures.
- Confidence calibration is not claimed.

The project also includes backend tests, database migrations, and a frontend build and testing workflow. Refer to the project test results and deployment documentation for the exact verification status of each environment.

---

## 7. Project Status

| Component | Status |
|---|---|
| FastAPI backend | Implemented |
| Database schema and Alembic migration | Implemented |
| Conflict-aware decision engine | Implemented |
| Bitemporal memory and provenance | Implemented |
| Authentication and organization isolation | Implemented |
| React frontend | Implemented |
| Evaluation harness | Implemented |
| Docker configuration | Written; Docker execution not verified |
| Anthropic LLM extraction | Code path exists; live API execution not verified |
| Public cloud deployment | Not yet completed |

**Important:** The application is not publicly deployed yet. Deployment configuration and instructions are provided in `docs/DEPLOYMENT.md`.

---

## 8. Running the Project Locally

### Prerequisites
- Python 3.12 or compatible version
- Node.js and npm
- Git

### Backend Setup

Open a terminal:

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Backend: `http://localhost:8000`

API documentation: `http://localhost:8000/api/docs`

### Frontend Setup

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:5173`

The frontend development server proxies API requests to the backend.

### Run Tests and Evaluation

From the backend directory:

```bash
pytest -q
python -m evaluation.run_eval
```

The evaluation command regenerates:

`backend/evaluation/report.json`

### Docker

The project includes Docker configuration. To try it in an environment with Docker installed:

```bash
docker compose up --build
```

Docker execution has not yet been verified in the original build environment.

---

## 9. Known Limitations

- Information extraction currently supports specific sentence patterns through approximately 30 regex rules.
- Pronoun resolution and general coreference resolution are not implemented.
- The optional LLM extraction path has not been verified with a live API key.
- Conflicts between two pending claims are not linked to each other.
- The default embedding method is lexical hashing rather than a neural embedding model.
- `pgvector` is not currently used.
- The knowledge graph uses NetworkX; a Neo4j implementation is not included.
- Evaluation results are based on a small developer-created labelled dataset.

These limitations define the current scope and provide clear directions for future development.

---

## 10. Future Enhancements

- Integrate and validate LLM-based information extraction.
- Add pronoun and coreference resolution.
- Expand evaluation using larger, independently labelled datasets.
- Integrate persistent vector search for semantic retrieval.
- Add a Neo4j-backed graph implementation.
- Improve production deployment, monitoring, and scalability.
- Strengthen automated testing across deployment environments.

---

## 11. Documentation

Additional project documentation:

- `docs/ARCHITECTURE.md` — System architecture and design.
- `docs/DEPLOYMENT.md` — Deployment instructions and checklist.
- `docs/VIVA.md` — Module-wise project explanation.

---

**MemoryMesh X — Building AI memory that does more than remember: it verifies, explains, and evolves.**
