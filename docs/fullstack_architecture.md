# Application architecture

```mermaid
flowchart LR
  Browser[React production bundle] -->|HTTP JSON| API[NestJS modular monolith]
  API -->|Prisma pool| DB[(PostgreSQL)]
  Import[Python catalogue importer] -->|psycopg transactions| DB
  Snapshot[Notebook 01 Parquet] --> Import
  API -->|HTTP JSON and request ID| ML[FastAPI]
  ML -. optional startup load .-> Files[Read-only model bundle]
```

Nginx serves the compiled React bundle on port 5173. Vite runs during image build and native development. The browser contacts NestJS. NestJS owns public application contracts, input validation, errors and transactions. Keeping application features in one deployable process allows foreign keys and local transactions to protect relationships between users, content and events. Modules provide boundaries without adding a separate network dependency for every table. The database module provides a single Prisma client. The health controller and movie service share that pool.

FastAPI owns the resident Notebook 08 engine. Only the inference routes need it. NestJS checks catalogue readiness and input availability, translates the application DTO, forwards the request ID, then validates both returned fingerprints against CatalogSnapshot. It fetches the available result rows together and restores the engine's order. Application account UUIDs never identify training users. The personal preview accepts explicit transient history and performs no writes.

The browser can browse while inference is disabled. In Compose the backend waits for PostgreSQL health and ML process creation. Its own readiness checks database access. The ML probe checks liveness in disabled mode and engine readiness in enabled mode. A failed model cannot produce a successful recommendation.

PostgreSQL provides relational constraints, atomic updates, indexed lookups and query plans. Prisma supplies generated TypeScript types and ordered migrations. The offline importer uses Arrow and parameterized PostgreSQL statements because the source is Parquet and a bulk batch should avoid per-row HTTP and ORM calls. Snapshot checks and the same SQL constraints protect both writers.

The database stores metadata, identity mappings and application records. Large vectors, FAISS files and rankers stay in private versioned artifacts. Copying them into movie rows would increase backup size and couple catalogue reads to model releases. The existing Python source stays at the repository root. The ML Dockerfile uses a root build context so it can import that implementation. No artifacts are copied into images.

See the [schema](database_schema.md), [API](api_conventions.md), [import process](catalog_import.md), [local setup](development_setup.md) and [verification report](phase1_completion_report.md).
