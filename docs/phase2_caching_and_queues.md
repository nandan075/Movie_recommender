# Phase 2 caching and queues

```mermaid
flowchart LR
  Mutation --> Transaction[PostgreSQL state, event and history version]
  Read --> Version[Read database history version]
  Version --> Hit{Cache lookup}
  Hit -->|Hit| Return
  Hit -->|Miss| Inference --> Metadata --> TTL[Store with TTL] --> Return
```

Cache keys hash canonical parameters with a v2 namespace. Similar and personal keys include the model version and both catalogue fingerprints. Personal keys include the account and history version. The service coalesces in-flight misses per process. Movie details live for five minutes, browsing for one minute and predictions for two minutes. A PostgreSQL transaction advances the history version with a state change. Old keys expire on their own. Direct catalogue reimports can have a short browse and detail TTL window.

Only real persisted half-star ratings become history. A user without ratings can get filtered popularity or content from explicit favorites. Views and clicks need opt-in, accept a caller-generated idempotency key, and are separate from ranking inputs. List and favorite mutations record events and change the version. They do not manufacture feedback weights.

Redis uses an atomic increment and expiration for fixed-window IP budgets. Auth returns 503 on an outage. Public requests continue with a bounded in-process budget. AOF retains rate state and queue history. A 64 MiB Redis limit with noeviction protects queue and rate state. On full Redis, writes can fail. Monitor command errors and memory before changing the limit.

BullMQ schedules cleanup in 15-minute buckets with stable IDs. Each job deletes at most 250 expired sessions and 250 expired reset rows. Failed jobs retry three times total with exponential backoff and retain bounded history. Admins can inspect the last failed jobs and retry after diagnosis. Cleanup is idempotent, periodic and safe to replay. The job scheduler and worker share the backend process and can be disabled with WORKER_ENABLED=false. Domain writes and events commit in PostgreSQL. Cleanup is recoverable maintenance, so it does not require a transactional outbox. The implementation avoids extra prediction work on every mutation.
