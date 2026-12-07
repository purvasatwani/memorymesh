# Explaining MemoryMesh X (viva / pitch notes)

**One-liner**: a memory layer that decides *what to do* with new information (replace, modify, coexist, reject, ask a human) instead of appending it.

| Module | One-sentence explanation | Where |
|---|---|---|
| Extraction | Ordered regex rules turn sentences into (entity, attribute, value, old value, context, dates); unknown stays unknown. | `services/extraction.py` |
| Conflict detection | Entity + attribute matching first; then context comparison; only same-context different values are conflicts. | `pipeline.evaluate`, `temporal.context_diff` |
| Decision engine | Priority rules: injection → end-of-validity → duplicate → sensitive/untrusted → contradiction logic → high-impact gate. | `pipeline.py` |
| Temporal | Valid time + transaction time; superseding closes validity, never deletes. | `temporal.py`, `models.Memory` |
| Provenance | Every memory has a source (type, author, reliability + *why*, excerpt, verification); corroborators in `memory_sources`. | `models.Source` |
| Confidence | Weighted components minus contradiction penalty, with per-change explanations. Heuristic, not a probability. | `confidence.py` |
| Graph | Derived from DB each time (cached per org version); NetworkX behind `GraphStore`. | `graph.py` |
| Retrieval | Rule-based question understanding → entity/attribute/time → bitemporal filter → answer + sources + conflicts + gaps. Says "no evidence" otherwise. | `retrieval.py` |
| Time Machine | Snapshot at (valid_at, known_at) + diff between two dates. | `routers/insight.py` |
| Impact | Graph traversal over confirmed relationships (depth 1) vs inferred (depth 2, downstream, name mentions). | `impact.py` |
| Multi-perspective | Different scope or speaker role ⇒ coexist; same scope + different roles ⇒ human review. | `pipeline._decide_against` |
| Security | Rules INJ-001…007; data is never executed; flagged sources force review; RBAC; org isolation. | `security.py` |
| Lifecycle / forgetting | Explicit `valid_to` expires; age only flags uncertainty; hard delete cleans all derived state. | `lifecycle.py` |

**Likely questions**
- *Is this AI?* Hybrid, honestly: NLP-style rule extraction, lexical similarity, rule-based reasoning, graph analysis. LLM is an optional extraction fallback (untested without a key). Decisions are never made by an LLM, so they are reproducible.
- *Why not just newest-wins?* A newer anonymous claim must not overwrite a verified fact; see scenario 4 and 10.
- *Why are the evaluation numbers so high?* Small hand-written set aligned with the rules; it proves no regressions and baseline gaps, not real-world accuracy. It did find two real bugs.
- *Is confidence a probability?* No, it is an explainable ordinal score.
