# CineMatch production architecture

Phase 4 uses one existing x86-64 host. The tested boundary is Nginx on loopback HTTPS. The six Compose services retain the full PostgreSQL catalogue, Redis and BullMQ, the React interface and unchanged CPU inference.

```mermaid
flowchart LR
    Visitor[Local browser] -->|HTTPS| Edge[Nginx gateway]
    subgraph Web[Web network]
      Edge -->|Vite files and SPA routes| FE[Nginx static frontend]
      Edge -->|Same-origin API| API[NestJS]
    end
    subgraph Private[Internal network]
      API -->|Prisma and PostgreSQL credentials| DB[(PostgreSQL 17)]
      API -->|Redis protocol| Queue[(Redis 7.4 and BullMQ)]
      API -->|Bounded HTTP requests| ML[FastAPI CPU worker]
      ML -->|Read-only| Model[Private Notebook 08 bundle]
    end
```

## Data and request path

- React and TypeScript use the relative `/api/v1` URL. Nginx serves SPA entry points, allows hashed assets to be cached and requires browsers to revalidate HTML. Node and model dependencies are outside the static bundle.
- NestJS owns authentication, authorization, catalogue search, reviews, ratings, private collections and personalization inputs. Prisma models connect movies, genres and external IDs to independently stored user records. The catalogue snapshot records both model-compatible fingerprints. Native Postgres indexes support typed browsing and trigram search.
- Redis caches public catalogue content and user-scoped recommendations with TTLs. Mutations invalidate affected cached results. BullMQ uses the same Redis instance for low-volume maintenance. Append-only persistence and `noeviction` protect essential queue state. NestJS uses one worker slot.
- FastAPI loads Notebook 08 and warms one CPU inference worker. Semantic retrieval uses Sentence-BERT embeddings, collaborative retrieval uses matrix factorization and the selected hybrid routes use LambdaRank and cold-start FAISS candidates. NestJS hydrates ranked IDs and preserves the model's order. It imposes a request deadline and reports inference availability separately from catalogue availability.

## Network and security controls

The Compose overlay publishes only the two gateway ports on `127.0.0.1`. PostgreSQL, Redis and inference connect only to the internal network. The gateway and static frontend cannot directly reach those three containers. The bridge is a single-host trust boundary. Database connections authenticate, NestJS verifies callers and resource ownership, and the inner ML and Redis connections rely on container network isolation. A multi-host deployment would require authenticated inference calls, database and Redis TLS and private routing before opening any ingress.

Nginx owns TLS, request correlation, body limits and browser security headers. Same-origin refresh cookies remain secure and HTTP-only. NestJS enforces configured origins and validates input, rotates refresh tokens, revokes sessions and closes authentication during Redis failure. Password reset mail is disabled in production. The owner keeps the private model, secrets, certificate keys and backups outside Git. Application logs carry operational events rather than request bodies or tokens.

## Operations and growth

Compose health checks and the startup launcher keep the first demo launch behind a real model and catalogue check. CI validates migrations, lint, types, builds, a fixture-based app suite and the frozen path comparison. Release decisions use the private real-data replay and observed host capacity alongside CI. The [runbook](production_runbook.md) covers operation and [recovery](backup_and_recovery.md) preserves volumes and image identity.

Future horizontal deployment could separate search, queue and inference roles if traffic justifies it. PostgreSQL would need pool and standby capacity planning. Queue and cache could use separate Redis instances. Each additional ML process would require new memory and throughput measurements. Those designs are outside the demonstrated single-host setup.
