# Phase 2 database design

```mermaid
erDiagram
  USER ||--o| USER_PROFILE : owns
  USER ||--o{ SESSION : opens
  SESSION ||--o{ SPENT_TOKEN : records
  USER ||--o{ PASSWORD_RESET : requests
  USER ||--o{ RATING : sets
  USER ||--o{ REVIEW : writes
  USER ||--o{ FAVORITE : saves
  USER ||--o{ WATCHLIST : owns
  WATCHLIST ||--o{ WATCHLIST_ITEM : includes
  MOVIE ||--o{ WATCHLIST_ITEM : references
  MOVIE ||--o{ RATING : receives
  MOVIE ||--o{ REVIEW : receives
  MOVIE ||--o{ FAVORITE : references
  USER ||--o{ INTERACTION : records
  MOVIE ||--o{ INTERACTION : references
```

The migration backfills private Watch later lists from existing membership and preserves movie foreign keys and timestamps. A composite foreign key ties each item to the list and owner. Composite uniqueness deduplicates ratings, reviews, favorites, list items and event keys. User settings and preferences use the existing relational preferences and a new profile. Authentication deactivation revokes sessions and reset links, makes shared lists private and hides reviews. Existing ratings, reviews and other account data are retained under the original account.

The expiry indexes support bounded cleanup. Membership, favorite and updated-rating indexes match list and history lookups. Two separate concurrent partial indexes support newer and popular available movie browsing. Literal title searches retain the existing trigram index. See the measured query plans in the performance report.

Run all five Prisma migrations against a backup copy first. Pause application writers during the upgrade. Take a PostgreSQL backup and verify restore before migrating a live environment. The account migration is transactional with a five-second lock timeout. If a concurrent index build is interrupted, check pg_index for invalid indexes and reconcile that failed migration before retrying. After Phase 2 writes begin, changing back to the Phase 1 image leaves additive schema changes in place. Restoring a Phase 1 snapshot discards later writes in that restored copy. Preserve backups and export those writes before any rollback.
