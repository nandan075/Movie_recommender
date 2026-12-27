# Phase 1 placement notes

## Explaining the production checks

- **Build and runtime isolation.** [The frontend image](../frontend/Dockerfile) compiles TypeScript and React in Node and copies only static assets into an unprivileged Nginx runtime. A browser-visible Vite setting is fixed during the build. A server-side connection URL stays private and can change at container creation.
- **Readiness and failure isolation.** [Compose](../docker-compose.yml) waits for database health before starting NestJS. A model can take much longer to load. Requiring it before serving the catalogue would turn an inference outage into a browsing outage.
- **Connection reuse and batching.** A single injected Prisma pool serves each NestJS process. A ranked list requires one metadata lookup and an ID map to restore order. Parallel clients can increase throughput until the serialized engine or another shared resource creates a queue.
- **Measurement.** [The load driver](../scripts/loadtest.py) checks every timed response against direct predictions and SQL titles. Interpret P95 alongside request rate and errors. More in-flight requests can increase waiting time without increasing completed requests per second.
- **Memory accounting.** [The sampler](../scripts/resources.py) records Linux cgroup working sets, VM swap traffic and host usage separately. The Windows total already includes the VM. Adding container memory to that total double-counts the same physical RAM. File-backed pages can be evicted. Cumulative swap-in and swap-out deltas reveal paging activity that a single swap occupancy reading misses.
- **Recovery and correctness.** A successful restart proves little about persistence until the catalogue count and fingerprints are checked. Frozen historical query cohorts test model equivalence. A real browser exercises CORS, request handling, rendering and recovery.

## Walk through one request

A browser renders the React component in [App.tsx](../frontend/src/App.tsx). Its effect calls [api.ts](../frontend/src/api.ts). The HTTP client asks NestJS for readiness and a small page. The client knows the URL and response shape. PostgreSQL credentials stay on the server. This is the client-server boundary.

A REST-style GET reads a resource. `GET /api/v1/movies/0` reads one canonical movie. A 200 returns a movie, a 400 means the ID cannot be parsed, a 404 means the requested resource is unavailable, and a 503 on readiness means a dependency prevents service. A collection with zero rows is a successful empty page.

## NestJS concepts in the request path

| Concept | Where and why it matters |
| --- | --- |
| Module | [AppModule](../backend/src/app.module.ts) composes configuration, health and movies. DatabaseModule exports one shared provider. |
| Controller | [MoviesController](../backend/src/movies/movies.module.ts) binds URL and query fields to controller parameters. It delegates ordering and availability rules to MoviesService. |
| Provider and dependency injection | Nest constructs MoviesService with Database. Constructor injection makes dependencies explicit. The readiness test temporarily substitutes a failed availability check. |
| DTO and validation pipe | Pagination describes a page and limit. A strict digit transform rejects decimals. Class validators bound the integers, and the global pipe rejects unexpected query keys. |
| Middleware | [configure](../backend/src/common/http.ts) assigns a request ID before routing and records the finished status. It runs even when validation rejects the request. |
| Interceptor | An interceptor can wrap the controller result as an observable, for example for timing or response conversion. Phase 1 uses middleware for HTTP completion and explicit response DTOs, so it needs no extra interceptor. |
| Exception filter | ErrorsFilter maps failures to status, safe message and request ID. A caller can quote the ID without seeing a driver stack trace. |
| Environment variables | [Environment validation](../backend/src/config/environment.ts) checks connection URL, ports, origins and log level at startup. Browser config is public. |
| ORM and connection pool | Prisma translates typed findMany and findUnique calls to SQL. One provider reuses a finite set of database connections. A client per request could exhaust PostgreSQL connections. The shutdown hook disconnects it. |

## Database reasoning

A primary key identifies one row. Movie.id is the internal join key. Movie.canonicalId is a unique alternate key from the ML snapshot. ExternalMovieId uses a composite primary key, so the number 1 can belong to different source namespaces. A foreign key prevents linking an event to a missing movie.

Normalization separates independent facts. A movie can have many genres and a genre many movies. MovieGenre stores each pair once. FavoriteGenre and PreferredLanguage can change independently of each other. This avoids editing a JSON blob to add a single preference. A composite index on (userId, occurredAt) helps read one user's recent events. It cannot efficiently answer every query by time alone.

A migration is versioned SQL that moves a database to a defined state. Prisma generates much of the [initial migration](../backend/prisma/migrations/202612210001_foundation/migration.sql). Manual checks encode constraints such as half-star ratings. Test the migration on a new database before using migrate deploy.

[The importer](../scripts/catalog.py) stages rows and upserts within a transaction. Atomicity means a conflict rolls back that batch. Consistency comes from identity checks and database constraints. Isolation prevents another transaction from reading uncommitted changes. Durability means committed rows survive a normal database restart. Batches can commit independently. Rerunning the same snapshot is idempotent because unchanged rows are skipped and unique relationship keys prevent duplicates.

Use EXPLAIN ANALYZE to see the plan the optimizer chose and how much work occurred. On 36 fixture movies a sequential scan was reasonable. An index consumes storage and slows writes. Measure the new partial trigram and cursor indexes again on the full catalogue before drawing performance conclusions.

## Services and operations

A Docker image contains application files and dependencies. A container is a running instance. The [Compose file](../docker-compose.yml) gives containers DNS names such as db. A browser uses localhost. A named PostgreSQL volume retains data when the container is replaced. The model mount is read-only. The test database deliberately uses temporary storage.

Liveness checks whether a process responds. Readiness checks whether it can do its job. FastAPI can be live and return 503 for model readiness. Movie inspection still works because only the two prediction routes require the ML client. This keeps the heavier Python service separate without splitting every application module into a new network service.

## Practice questions

1. **Why can a database movie ID differ from the recommender ID?** Database sequences are local. Model matrices use zero-based catalogue rows. A unique mapping and a snapshot fingerprint join them safely.
2. **Why avoid matching TMDB and MovieLens using equal numbers?** Each provider assigns IDs independently. The preprocessing mappings explicitly resolve them.
3. **What happens if an import stops at batch 50?** Earlier commits persist. Retry the same verified snapshot. The current transaction either commits or rolls back.
4. **How is a second rating prevented?** The composite user/movie primary key rejects another row. Future updates should change that row.
5. **Why fetch one more movie than requested?** The extra row indicates a next page without counting the entire table.
6. **Why keep impressions separate from likes?** Exposure alone does not demonstrate preference. Inferring a label could bias later training.
7. **Why keep vectors outside PostgreSQL?** The engine needs contiguous arrays and indexes tied to a model release. Metadata lookups do not need those bytes.
8. **How would you troubleshoot an empty screen?** Trace the response request ID, readiness, migration status, import report and the available flag. Check the configured browser origin separately.
9. **Why use a modular monolith here?** Application features share relationships and transactions. Independent deployment of inference addresses the main runtime difference with limited operational complexity.

## From request to response

Follow [the implementation map](phase1_completion_report.md#h-backend-and-system-design) alongside [the API contract](api_conventions.md). A useful exercise is to trace an X-Request-ID through the NestJS controller, the inference client and the Python service. Compare the HTTP duration with the nested engine interval. Adding those two values would count inference twice. Run the same workload with two clients and compare throughput with P95. One shared engine protects memory but serialized ranking can increase queue time.
