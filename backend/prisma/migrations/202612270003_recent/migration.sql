CREATE INDEX CONCURRENTLY "Movie_browse_recent"
  ON "Movie" (year DESC NULLS LAST, "canonicalId") WHERE available;
