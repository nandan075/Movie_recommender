# Application architecture

```mermaid
flowchart LR
  Browser[React and Vite] -->|HTTP JSON| API[NestJS modular monolith]
  API -->|Prisma pool| DB[(PostgreSQL)]
  Import[Python catalogue importer] -->|psycopg transactions| DB
  Snapshot[Notebook 01 Parquet] --> Import
  API -. future internal call .-> ML[FastAPI]
  ML -. optional startup load .-> Files[Read-only model bundle]
```

The browser contacts NestJS. NestJS owns public application contracts, input validation, errors and transactions. Keeping application features in one deployable process allows foreign keys and local transactions to protect relationships between users, content and events. Modules provide boundaries without adding a separate network dependency for every table. The database module provides a single Prisma client. The health controller and movie service share that pool.

FastAPI isolates the existing Python numerical stack and its memory-heavy lifecycle. Its probes run independently while a release is pending. Phase 1 has no recommendation endpoint or backend call into inference. Phase 4 can resolve authorized history to canonical IDs, obtain ranked IDs from a resident engine, fetch available rows in a single database query and restore the original ranking order. Confirm the bundle catalogue fingerprint matches CatalogSnapshot before enabling that flow. Application account UUIDs do not identify training users.

PostgreSQL provides relational constraints, atomic updates, indexed lookups and query plans. Prisma supplies generated TypeScript types and ordered migrations. The offline importer uses Arrow and parameterized PostgreSQL statements because the source is Parquet and a bulk batch should avoid per-row HTTP and ORM calls. Snapshot checks and the same SQL constraints protect both writers.

The database stores metadata, identity mappings and application records. Large vectors, FAISS files and rankers stay in private versioned artifacts. Copying them into movie rows would increase backup size and couple catalogue reads to model releases. The existing Python source stays at the repository root. The ML Dockerfile uses a root build context so it can import that implementation. No artifacts are copied into images.

See the [schema](database_schema.md), [API](api_conventions.md), [import process](catalog_import.md), [local setup](development_setup.md) and [verification report](phase1_report.md).
