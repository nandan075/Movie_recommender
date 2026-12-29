# Phase 2 architecture

```mermaid
flowchart LR
  UI[React] -->|REST and bearer access| API[NestJS]
  API --> Auth[Auth and account]
  API --> Catalogue[Catalogue and activity]
  API --> Rank[Recommendation orchestration]
  Auth --> PG[(PostgreSQL)]
  Catalogue --> PG
  Rank --> PG
  Rank -->|Bounded prediction and request ID| ML[FastAPI Notebook 08]
  API -->|Cache and request budgets| Redis[(Redis)]
  API -->|Maintenance queue| Redis
  Redis --> Worker[One optional worker in API process]
  Worker --> PG
```

NestJS owns API validation, authorization, database access and label enrichment. FastAPI receives explicit histories or bounded onboarding fields. It shares a single read-only deployment mount and a single inference worker. The frontend keeps access tokens in memory. Password verification and session persistence stay in NestJS.

Prisma has one shared pool per API process. The default pool has five connections and a five-second acquisition timeout. URL settings override these values. List projections and recommendation enrichment avoid fetching movie graphs. Response and operational errors carry a request ID. Standard logs use the route template and timing. The admin diagnostics endpoint reports database timing, Redis counters, queue outcomes and model readiness. Per-process counters reset with the API.

Movie and model routes use bounded requests. The existing inference client retries one safe connection or gateway failure and avoids retrying an elapsed inference timeout. Deployment keeps FastAPI on the private Compose network. A dedicated circuit breaker is deferred until traffic and failure patterns justify it.
