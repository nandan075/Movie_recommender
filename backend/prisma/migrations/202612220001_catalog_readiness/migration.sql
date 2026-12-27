-- A batch import may be interrupted. Do not enable ranking until every ID was validated.
ALTER TABLE "CatalogSnapshot" ADD COLUMN "verifiedRows" integer NOT NULL DEFAULT 0
    CHECK ("verifiedRows" >= 0);
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX "Movie_available_title_trgm" ON "Movie" USING gin (title gin_trgm_ops) WHERE available;
CREATE INDEX "Movie_available_canonical" ON "Movie" ("canonicalId") WHERE available;
