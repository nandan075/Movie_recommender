BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TYPE "EventType" ADD VALUE 'RATING_SET';
ALTER TYPE "EventType" ADD VALUE 'RATING_REMOVED';
ALTER TYPE "EventType" ADD VALUE 'FAVORITED';
ALTER TYPE "EventType" ADD VALUE 'UNFAVORITED';
ALTER TYPE "EventType" ADD VALUE 'LIST_ADD';
ALTER TYPE "EventType" ADD VALUE 'LIST_REMOVE';

-- AlterTable
ALTER TABLE "User" ADD COLUMN     "historyVersion" INTEGER NOT NULL DEFAULT 0;

-- AlterTable

-- AlterTable
ALTER TABLE "FavoriteMovie" ADD COLUMN     "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP;

-- AlterTable
ALTER TABLE "Interaction" ADD COLUMN     "eventKey" UUID;

-- CreateTable
CREATE TABLE "Watchlist" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "name" VARCHAR(80) NOT NULL,
    "isPublic" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMPTZ(3) NOT NULL,

    CONSTRAINT "Watchlist_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UserProfile" (
    "userId" UUID NOT NULL,
    "bio" VARCHAR(400) NOT NULL DEFAULT '',
    "trackViews" BOOLEAN NOT NULL DEFAULT false,
    "updatedAt" TIMESTAMPTZ(3) NOT NULL,

    CONSTRAINT "UserProfile_pkey" PRIMARY KEY ("userId")
);

-- CreateTable
CREATE TABLE "PasswordReset" (
    "digest" TEXT NOT NULL,
    "userId" UUID NOT NULL,
    "expiresAt" TIMESTAMPTZ(3) NOT NULL,

    CONSTRAINT "PasswordReset_pkey" PRIMARY KEY ("digest")
);

-- CreateTable
CREATE TABLE "SpentToken" (
    "digest" TEXT NOT NULL,
    "sessionId" UUID NOT NULL,

    CONSTRAINT "SpentToken_pkey" PRIMARY KEY ("digest")
);

-- CreateIndex
CREATE UNIQUE INDEX "Watchlist_id_userId_key" ON "Watchlist"("id", "userId");

-- CreateIndex
CREATE UNIQUE INDEX "Watchlist_userId_name_key" ON "Watchlist"("userId", "name");

-- CreateIndex
CREATE INDEX "PasswordReset_expiresAt_idx" ON "PasswordReset"("expiresAt");

-- CreateIndex
CREATE INDEX "PasswordReset_userId_idx" ON "PasswordReset"("userId");

-- CreateIndex
CREATE INDEX "SpentToken_sessionId_idx" ON "SpentToken"("sessionId");

-- CreateIndex
CREATE INDEX "Rating_userId_updatedAt_movieId_idx" ON "Rating"("userId", "updatedAt" DESC, "movieId");

-- CreateIndex
-- Existing single lists become private lists, retaining every membership.
ALTER TABLE "WatchlistItem" ADD COLUMN "listId" UUID;
INSERT INTO "Watchlist" ("id","userId","name","updatedAt")
  SELECT DISTINCT "userId","userId",'Watch later',now() FROM "WatchlistItem";
UPDATE "WatchlistItem" SET "listId" = "userId";
ALTER TABLE "WatchlistItem" DROP CONSTRAINT "WatchlistItem_pkey",
  ALTER COLUMN "listId" SET NOT NULL,
  ADD CONSTRAINT "WatchlistItem_pkey" PRIMARY KEY ("listId", "movieId");

-- Support the Phase 1 insert contract during migration.
CREATE FUNCTION default_watchlist() RETURNS trigger LANGUAGE plpgsql AS $body$
BEGIN
  IF NEW."listId" IS NULL THEN
    INSERT INTO "Watchlist" ("id","userId","name","updatedAt")
    VALUES (NEW."userId", NEW."userId", 'Watch later', now())
    ON CONFLICT ("userId","name") DO UPDATE SET "name"=EXCLUDED."name"
    RETURNING "id" INTO NEW."listId";
  END IF;
  RETURN NEW;
END;
$body$;
CREATE TRIGGER assign_default_list BEFORE INSERT ON "WatchlistItem"
  FOR EACH ROW EXECUTE FUNCTION default_watchlist();

CREATE INDEX "WatchlistItem_listId_addedAt_movieId_idx" ON "WatchlistItem"("listId", "addedAt" DESC, "movieId");

-- CreateIndex
CREATE INDEX "FavoriteMovie_userId_createdAt_movieId_idx" ON "FavoriteMovie"("userId", "createdAt" DESC, "movieId");

-- CreateIndex
CREATE INDEX "Session_expiresAt_idx" ON "Session"("expiresAt");

-- CreateIndex
CREATE UNIQUE INDEX "Interaction_userId_eventKey_key" ON "Interaction"("userId", "eventKey");

-- AddForeignKey
ALTER TABLE "WatchlistItem" ADD CONSTRAINT "WatchlistItem_listId_userId_fkey" FOREIGN KEY ("listId", "userId") REFERENCES "Watchlist"("id", "userId") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Watchlist" ADD CONSTRAINT "Watchlist_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "UserProfile" ADD CONSTRAINT "UserProfile_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PasswordReset" ADD CONSTRAINT "PasswordReset_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "SpentToken" ADD CONSTRAINT "SpentToken_sessionId_fkey" FOREIGN KEY ("sessionId") REFERENCES "Session"("id") ON DELETE CASCADE ON UPDATE CASCADE;
COMMIT;
