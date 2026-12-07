# Architecture

```mermaid
flowchart LR
  UI[React + TS + Tailwind\nCytoscape / Recharts] -->|REST /api, JWT| API[FastAPI routers]
  API --> PIPE[Decision pipeline]
  subgraph Engine[services/]
    EXT[extraction\n(rules; optional LLM)] --> ER[entity resolution]
    ER --> DEC[evaluate: conflict classes\n+ decision rules]
    DEC --> APPLY[apply plan\n(atomic transaction)]
    SEC[injection scan] --> DEC
    CONF[confidence engine] --- APPLY
    TEMP[bitemporal / lineage relink] --- APPLY
    IMP[impact analysis\n(NetworkX)] --- DEC
  end
  PIPE --> EXT
  APPLY --> DB[(PostgreSQL / SQLite)]
  DB --> GRAPH[GraphStore (NetworkX)\nrebuilt from DB, cached per org version]
  DB --> RET[retrieval: entity+attribute+time+validity+conflicts]
  GRAPH --> UI
  RET --> UI
```

## Tables
`organizations, users, sources, entities, memories (bitemporal), memory_sources (corroboration), memory_versions, conflicts, decisions,
relationships, memory_dependencies, verification_requests, audit_logs`. Every tenant table carries `org_id`; FKs, check constraints
(confidence 0–100, status enum), indexes on `(org_id, entity_id, attribute)` and `(org_id, status)`.

## Key decisions
- **Rows are beliefs.** Supersession closes `valid_to` and records *when we learned that* in `valid_to_history`; corrections mark the old row `corrected`. Nothing is overwritten.
- **Graph is derived from the DB**, never stored separately, so it cannot drift; `/api/graph/consistency` verifies it.
- **Preview = full run + rollback**, so "preview decision" is exact.
- **Intelligent forgetting**: hard delete removes relationships, versions, corroborations, conflicts, verification requests, redacts decision text and source excerpt, invalidates caches, keeps only retention-allowed audit metadata.
- **Lifecycle never expires by age alone**: only explicit `valid_to` expires; stale time-sensitive facts are flagged `validity_uncertain`.

## API (Swagger at `/api/docs`)
auth: `register, login, me, users` · memory: `POST /memories`, `POST /upload`, `POST /extract`, `POST /conflicts/detect`, `GET /memories[/id[/history|/confidence]]`,
`conflicts[/id/resolve]`, `verifications[/id/resolve]` · time: `timemachine/{snapshot,timeline,compare}` · `graph[/node/id|/consistency]` · `query` · `impact/analyze` · `gaps` ·
`sources`, `decisions`, `audit`, `dashboard` · `settings`, `lifecycle/run`, `export`, `DELETE org/data` · `demo/{session,scenarios,load,run,reset}` · `eval/{run,report}` · `health`, `health/db`.
