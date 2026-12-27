# PostgreSQL schema

The authoritative definitions are [schema.prisma](../backend/prisma/schema.prisma) and the [initial migration](../backend/prisma/migrations/202612210001_foundation/migration.sql). SQL adds checks that Prisma 6 cannot express. Dates use DATE for releases and timezone-aware timestamps for events.

```mermaid
erDiagram
  Movie ||--o{ ExternalMovieId : identifies
  Movie ||--o{ MovieGenre : has
  Genre ||--o{ MovieGenre : classifies
  User ||--o{ Rating : gives
  Movie ||--o{ Rating : receives
  User ||--o{ Review : writes
  Movie ||--o{ Review : receives
  User ||--o{ WatchlistItem : saves
  Movie ||--o{ WatchlistItem : saved
  User ||--o{ FavoriteGenre : chooses
  Genre ||--o{ FavoriteGenre : preferred
  User ||--o{ FavoriteMovie : chooses
  Movie ||--o{ FavoriteMovie : preferred
  User ||--o{ PreferredLanguage : chooses
  User ||--o{ Session : owns
  User o|--o{ RecommendationRequest : requests
  RecommendationRequest ||--o{ RecommendationItem : returns
  Movie ||--o{ RecommendationItem : appears
  User o|--o{ Interaction : performs
  Movie ||--o{ Interaction : concerns
  RecommendationRequest o|--o{ Interaction : attributes
  CatalogSnapshot {
    int id PK
    string catalogueSha256
    string preprocessingSha256
  }
```

## Tables, access paths and deletion

| Table | Keys, meaning and common lookups | Deletion behavior |
| --- | --- | --- |
| CatalogSnapshot | Singleton ID 1 locks imports to the catalogue and preprocessing fingerprints. The application uses one snapshot per database. | Independent provenance record. Preserve it with the database. |
| User | UUID, unique trimmed lowercase email, display name, password hash, role, status, verification flag and timestamps | Prefer disabling accounts. Reviews restrict deletion. |
| Movie | Internal serial PK, unique nonnegative canonical integer and unique source key. Metadata, optional runtime, artwork and statistics, availability, membership and India/CF flags. | Mark unavailable to retain mapping and history. External IDs, user records and events restrict physical deletion. |
| ExternalMovieId | Primary key (source, value), indexed movie FK. Several MovieLens IDs may share a movie. | Restrict movie deletion. |
| Genre / MovieGenre | Unique normalized genre. Composite movie/genre primary key and reverse genre/movie index. | Movie removal cascades to join rows. Referenced genre deletion is restricted. |
| Rating | User/movie primary key and movie index. Decimal half-stars from 0.5 to 5.0. SQL enforces range and step on the stored value. | Cascade on user removal, restrict movie. |
| Review | One editable review per user/movie. Nonempty content. Index on movie, visibility and descending creation time. | Both parents restricted to preserve moderation history. |
| WatchlistItem | Unique user/movie pair and index on user and descending added time. | Cascade user, restrict movie. |
| FavoriteMovie / FavoriteGenre / PreferredLanguage | User-first composite primary keys enforce unique choices. Language is a normalized two- or three-letter code. | Cascade user, restrict referenced genre and movie. |
| Session | UUID, unique token hash, issued, expiry and optional revocation times. Index on user and expiry. | Cascade user. No raw refresh token or Phase 1 auth flow. |
| RecommendationRequest | UUID, optional user, mode, version, time, nonnegative optional latency. Indexes on user/time and version/mode/time. | A removed user becomes null. Linked events or items restrict deletion. |
| RecommendationItem | Request/movie primary key and unique request/rank, positive rank and strategy. Movie index for analytics. | Restrict request and movie. |
| Interaction | Append-oriented bigint event ID, type, time, movie and optional user and request. Indexes on user/time, movie/type/time and request/type. | Removed user becomes null. Movie and request references restricted. |

Recommendations log delivered items without private input histories. Views, impressions, clicks, watched events, likes and dislikes have different meanings. No automatic positive labels are generated. The request link is optional and does not enforce that an event movie was returned. A future writer must check attribution. Events are append-oriented by convention.

The title/year B-tree supports equality and ordered lookups. Year alone, language/year and popularity descending with canonical tie-breaking have separate indexes. Unique constraints already index canonical IDs, source keys, emails and external pairs. The second migration enables pg_trgm and adds partial indexes over available rows, a GIN trigram index for title substrings and a canonical ID B-tree for cursor scans. The migration role needs extension privileges. CatalogSnapshot.verifiedRows stays zero until the importer validates full coverage. Rerun the import after upgrading an older database. See [recorded plans](query_plans.md). The fixture scans do not prove a production speedup.

## Changes

Generate the client after changing the schema. Use `npx prisma migrate dev --name meaningful_name` in backend on a disposable development database. Review the SQL and preserve the manual checks. Apply committed migrations with `npm run migrate` (Prisma migrate deploy) in a release environment. Never accept an unsolicited reset on persistent data. Follow [setup](development_setup.md) and [the import procedure](catalog_import.md).
