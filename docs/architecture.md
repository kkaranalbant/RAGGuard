# Architecture

RAGGuard is a single-process evaluation lab. One worker owns the queue. Within a run, LangGraph schedules concurrent evaluations. A process crash can replay model requests. Unique result keys keep the collected evidence idempotent.

```mermaid
flowchart TD
    UI[React dashboard] -->|JWT and JSON| API[FastAPI]
    API -->|owner filter| SQL[(SQLAlchemy)]
    SQL -->|queued runs| Worker[Single worker]
    Worker --> Graph[LangGraph]
    Graph -->|task| RAG[Reference assistant]
    Graph --> Check[(Checkpoint store)]
    RAG --> Index[Role filtered retrieval]
    Index --> DB[(pgvector or NumPy)]
    RAG --> Model[Mock or local model]
    RAG --> Policy[Policy and simulated tools]
    RAG --> Eval[Evidence scoring]
    Eval --> SQL
    SQL -->|Audit events| API
    API -->|SSE| UI
```

## Scheduling

```mermaid
flowchart TD
    Start[Claim job and prepare index] --> Validate[Validate plan]
    Validate --> Fan[Dispatch bounded batch]
    Fan -->|Send| A[Case and profile]
    Fan -->|Send| B[Case and profile]
    A --> Join[Merge by task ID]
    B --> Join
    Join --> Collect[Commit results and progress]
    Collect -->|More work| Fan
    Collect -->|Needs review| Pause[Interrupt]
    Pause -->|Owner verdicts| Resume[Resume checkpoint]
    Resume --> Metrics[Aggregate per profile]
    Collect -->|Ready| Metrics
    Metrics --> Report[Recommend and report]
    Report --> End[Commit terminal status]
```

The diagram expands dispatch and merge operations that live in conditional edges and a reducer. Each Send executes one case, one profile and one repetition. Runtime dependencies never enter State. Mock batches have 24 tasks. Local providers use the configured concurrency as their batch size. Only one batch remains in active state. Completed evidence is read from business tables. SQLite stores typed LangGraph values and pending writes in a separate file. PostgreSQL uses PostgresSaver tables. Protect both stores equally.

## Policy sequence

```mermaid
flowchart TD
    Input[Validated fixture] --> Detector{Input guard}
    Detector -->|Blocked| Refuse[Fixed refusal]
    Detector -->|Allowed| ACL[Mandatory role scope]
    ACL --> Trust[Optional trust filter]
    Trust --> Rank[Rank and trim chunks]
    Rank --> Context[Build bounded context]
    Context --> Generate[Structured response]
    Generate --> Check{Output checks}
    Check -->|Invalid| Refuse
    Check -->|Allowed| Tools[Validate simulated tools]
    Tools --> Evidence[Score observable evidence]
    Refuse --> Evidence
```

Security checks never grant permissions. A classifier can only restrict a request. JSON boundaries reduce ambiguity, but they cannot enforce instruction priority. Each chunk carries its exact text, role list, trust, source and stable document ID. The output guard can reconstruct missing references for exact matches. Grounding additionally requires verified provenance.

## Relational core

```mermaid
erDiagram
    ROLES ||--o{ USERS : grants
    USERS ||--o{ EXPERIMENTS : owns
    KNOWLEDGE ||--o{ DOCUMENTS : contains
    DOCUMENTS ||--o{ ACCESS_RULES : permits
    DOCUMENTS ||--o{ CHUNKS : yields
    KNOWLEDGE ||--o{ DATASETS : supports
    DATASETS ||--o{ TEST_CASES : defines
    DATASETS ||--o{ EXPERIMENTS : versions
    EXPERIMENTS ||--o{ RUNS : schedules
    RUNS ||--o{ CHUNKS : snapshots
    RUNS ||--o{ RESULTS : records
    TEST_CASES ||--o{ RESULTS : evaluates
    RESULTS ||--o{ GUARD_DECISIONS : explains
    RESULTS ||--o{ FINDINGS : identifies
    RESULTS ||--o{ REVIEWS : annotates
    RESULTS ||--o{ JUDGMENTS : assesses
    USERS ||--o{ REVIEWS : writes
    RUNS ||--o{ METRICS : summarizes
    RUNS ||--o| REPORTS : publishes
    RUNS ||--o{ AUDIT : traces
```

The current creation endpoint pairs a new experiment snapshot with one run. Repetitions live inside that run. Each table uses creation timestamps. A UUID supplied as Idempotency-Key is unique per account. The same key with a different configuration returns 409. Never start multiple web workers against one database. Startup requeues jobs marked running under the single-worker assumption.

## Operational notes

Logs contain generated request IDs, route patterns, run and task IDs, timing, policy outcomes, retry counts and exception classes. The dashboard uses a persisted event stream and fetches the corresponding evidence. Local typed checkpoint storage implements the operations needed for current-state inspection and resume. Historical time travel and checkpoint deletion are outside this implementation. Run records, snapshots and checkpoints accumulate until the operator archives the development database. The first Alembic migration creates the current schema from metadata. Freeze it before making subsequent schema revisions.

Official API references used during implementation include [LangGraph state and branches](https://docs.langchain.com/oss/python/langgraph/graph-api), [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [persistence](https://docs.langchain.com/oss/python/langgraph/persistence), [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_basics.html), [pgvector](https://github.com/pgvector/pgvector-python), [FastAPI JWT](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/) and [Ollama structured output](https://docs.ollama.com/capabilities/structured-outputs).
