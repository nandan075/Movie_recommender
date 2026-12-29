-- Do not wrap concurrent builds in a transaction. Preserve the existing nonpartial indexes.
CREATE INDEX CONCURRENTLY "Movie_browse_popular"
  ON "Movie" (popularity DESC NULLS LAST, "canonicalId") WHERE available;
