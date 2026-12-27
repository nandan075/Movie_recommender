-- CreateSchema
CREATE SCHEMA IF NOT EXISTS "public";

-- CreateEnum
CREATE TYPE "Role" AS ENUM ('USER', 'ADMIN');

-- CreateEnum
CREATE TYPE "AccountStatus" AS ENUM ('ACTIVE', 'DISABLED', 'DELETED');

-- CreateEnum
CREATE TYPE "Source" AS ENUM ('TMDB', 'MOVIELENS', 'IMDB');

-- CreateEnum
CREATE TYPE "Visibility" AS ENUM ('PENDING', 'PUBLIC', 'HIDDEN');

-- CreateEnum
CREATE TYPE "EventType" AS ENUM ('VIEW', 'IMPRESSION', 'CLICK', 'WATCHED', 'LIKE', 'DISLIKE');

-- CreateEnum
CREATE TYPE "RecommendationMode" AS ENUM ('SIMILAR', 'PERSONAL', 'POPULAR', 'PREFERENCES');

-- CreateTable
CREATE TABLE "User" (
    "id" UUID NOT NULL,
    "email" VARCHAR(320) NOT NULL,
    "displayName" VARCHAR(100) NOT NULL,
    "passwordHash" TEXT NOT NULL,
    "role" "Role" NOT NULL DEFAULT 'USER',
    "status" "AccountStatus" NOT NULL DEFAULT 'ACTIVE',
    "emailVerified" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMPTZ(3) NOT NULL,

    CONSTRAINT "User_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CatalogSnapshot" (
    "id" INTEGER NOT NULL,
    "catalogueSha256" CHAR(64) NOT NULL,
    "preprocessingSha256" CHAR(64) NOT NULL,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "CatalogSnapshot_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Movie" (
    "id" SERIAL NOT NULL,
    "canonicalId" INTEGER NOT NULL,
    "sourceKey" TEXT NOT NULL,
    "title" TEXT NOT NULL,
    "originalTitle" TEXT,
    "overview" TEXT,
    "releaseDate" DATE,
    "year" SMALLINT,
    "runtimeMinutes" INTEGER,
    "language" TEXT,
    "posterPath" TEXT,
    "backdropPath" TEXT,
    "popularity" DOUBLE PRECISION,
    "ratingMean" DOUBLE PRECISION,
    "ratingCount" INTEGER,
    "available" BOOLEAN NOT NULL DEFAULT true,
    "isIndian" BOOLEAN NOT NULL,
    "hasBaseCf" BOOLEAN NOT NULL,
    "inTmdb" BOOLEAN NOT NULL,
    "inMovielens" BOOLEAN NOT NULL,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "Movie_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ExternalMovieId" (
    "source" "Source" NOT NULL,
    "value" TEXT NOT NULL,
    "movieId" INTEGER NOT NULL,

    CONSTRAINT "ExternalMovieId_pkey" PRIMARY KEY ("source","value")
);

-- CreateTable
CREATE TABLE "Genre" (
    "id" SERIAL NOT NULL,
    "name" TEXT NOT NULL,

    CONSTRAINT "Genre_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "MovieGenre" (
    "movieId" INTEGER NOT NULL,
    "genreId" INTEGER NOT NULL,

    CONSTRAINT "MovieGenre_pkey" PRIMARY KEY ("movieId","genreId")
);

-- CreateTable
CREATE TABLE "Rating" (
    "userId" UUID NOT NULL,
    "movieId" INTEGER NOT NULL,
    "value" DECIMAL(3,1) NOT NULL,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMPTZ(3) NOT NULL,

    CONSTRAINT "Rating_pkey" PRIMARY KEY ("userId","movieId")
);

-- CreateTable
CREATE TABLE "Review" (
    "userId" UUID NOT NULL,
    "movieId" INTEGER NOT NULL,
    "content" TEXT NOT NULL,
    "visibility" "Visibility" NOT NULL DEFAULT 'PENDING',
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMPTZ(3) NOT NULL,

    CONSTRAINT "Review_pkey" PRIMARY KEY ("userId","movieId")
);

-- CreateTable
CREATE TABLE "WatchlistItem" (
    "userId" UUID NOT NULL,
    "movieId" INTEGER NOT NULL,
    "addedAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "WatchlistItem_pkey" PRIMARY KEY ("userId","movieId")
);

-- CreateTable
CREATE TABLE "FavoriteGenre" (
    "userId" UUID NOT NULL,
    "genreId" INTEGER NOT NULL,

    CONSTRAINT "FavoriteGenre_pkey" PRIMARY KEY ("userId","genreId")
);

-- CreateTable
CREATE TABLE "FavoriteMovie" (
    "userId" UUID NOT NULL,
    "movieId" INTEGER NOT NULL,

    CONSTRAINT "FavoriteMovie_pkey" PRIMARY KEY ("userId","movieId")
);

-- CreateTable
CREATE TABLE "PreferredLanguage" (
    "userId" UUID NOT NULL,
    "language" VARCHAR(3) NOT NULL,

    CONSTRAINT "PreferredLanguage_pkey" PRIMARY KEY ("userId","language")
);

-- CreateTable
CREATE TABLE "Session" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "tokenHash" TEXT NOT NULL,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "expiresAt" TIMESTAMPTZ(3) NOT NULL,
    "revokedAt" TIMESTAMPTZ(3),

    CONSTRAINT "Session_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "RecommendationRequest" (
    "id" UUID NOT NULL,
    "userId" UUID,
    "mode" "RecommendationMode" NOT NULL,
    "modelVersion" TEXT NOT NULL,
    "latencyMs" INTEGER,
    "createdAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "RecommendationRequest_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "RecommendationItem" (
    "requestId" UUID NOT NULL,
    "movieId" INTEGER NOT NULL,
    "rank" INTEGER NOT NULL,
    "strategy" TEXT NOT NULL,

    CONSTRAINT "RecommendationItem_pkey" PRIMARY KEY ("requestId","movieId")
);

-- CreateTable
CREATE TABLE "Interaction" (
    "id" BIGSERIAL NOT NULL,
    "type" "EventType" NOT NULL,
    "userId" UUID,
    "movieId" INTEGER NOT NULL,
    "requestId" UUID,
    "occurredAt" TIMESTAMPTZ(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "Interaction_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "User_email_key" ON "User"("email");

-- CreateIndex
CREATE UNIQUE INDEX "Movie_canonicalId_key" ON "Movie"("canonicalId");

-- CreateIndex
CREATE UNIQUE INDEX "Movie_sourceKey_key" ON "Movie"("sourceKey");

-- CreateIndex
CREATE INDEX "Movie_title_year_idx" ON "Movie"("title", "year");

-- CreateIndex
CREATE INDEX "Movie_year_idx" ON "Movie"("year");

-- CreateIndex
CREATE INDEX "Movie_language_year_idx" ON "Movie"("language", "year");

-- CreateIndex
CREATE INDEX "Movie_popularity_canonicalId_idx" ON "Movie"("popularity" DESC, "canonicalId");

-- CreateIndex
CREATE INDEX "ExternalMovieId_movieId_idx" ON "ExternalMovieId"("movieId");

-- CreateIndex
CREATE UNIQUE INDEX "Genre_name_key" ON "Genre"("name");

-- CreateIndex
CREATE INDEX "MovieGenre_genreId_movieId_idx" ON "MovieGenre"("genreId", "movieId");

-- CreateIndex
CREATE INDEX "Rating_movieId_idx" ON "Rating"("movieId");

-- CreateIndex
CREATE INDEX "Review_movieId_visibility_createdAt_idx" ON "Review"("movieId", "visibility", "createdAt" DESC);

-- CreateIndex
CREATE INDEX "WatchlistItem_userId_addedAt_idx" ON "WatchlistItem"("userId", "addedAt" DESC);

-- CreateIndex
CREATE UNIQUE INDEX "Session_tokenHash_key" ON "Session"("tokenHash");

-- CreateIndex
CREATE INDEX "Session_userId_expiresAt_idx" ON "Session"("userId", "expiresAt");

-- CreateIndex
CREATE INDEX "RecommendationRequest_userId_createdAt_idx" ON "RecommendationRequest"("userId", "createdAt" DESC);

-- CreateIndex
CREATE INDEX "RecommendationRequest_modelVersion_mode_createdAt_idx" ON "RecommendationRequest"("modelVersion", "mode", "createdAt");

-- CreateIndex
CREATE INDEX "RecommendationItem_movieId_idx" ON "RecommendationItem"("movieId");

-- CreateIndex
CREATE UNIQUE INDEX "RecommendationItem_requestId_rank_key" ON "RecommendationItem"("requestId", "rank");

-- CreateIndex
CREATE INDEX "Interaction_userId_occurredAt_idx" ON "Interaction"("userId", "occurredAt" DESC);

-- CreateIndex
CREATE INDEX "Interaction_movieId_type_occurredAt_idx" ON "Interaction"("movieId", "type", "occurredAt");

-- CreateIndex
CREATE INDEX "Interaction_requestId_type_idx" ON "Interaction"("requestId", "type");

-- AddForeignKey
ALTER TABLE "ExternalMovieId" ADD CONSTRAINT "ExternalMovieId_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "MovieGenre" ADD CONSTRAINT "MovieGenre_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "MovieGenre" ADD CONSTRAINT "MovieGenre_genreId_fkey" FOREIGN KEY ("genreId") REFERENCES "Genre"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Rating" ADD CONSTRAINT "Rating_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Rating" ADD CONSTRAINT "Rating_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Review" ADD CONSTRAINT "Review_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Review" ADD CONSTRAINT "Review_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WatchlistItem" ADD CONSTRAINT "WatchlistItem_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WatchlistItem" ADD CONSTRAINT "WatchlistItem_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "FavoriteGenre" ADD CONSTRAINT "FavoriteGenre_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "FavoriteGenre" ADD CONSTRAINT "FavoriteGenre_genreId_fkey" FOREIGN KEY ("genreId") REFERENCES "Genre"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "FavoriteMovie" ADD CONSTRAINT "FavoriteMovie_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "FavoriteMovie" ADD CONSTRAINT "FavoriteMovie_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PreferredLanguage" ADD CONSTRAINT "PreferredLanguage_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Session" ADD CONSTRAINT "Session_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "RecommendationRequest" ADD CONSTRAINT "RecommendationRequest_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "RecommendationItem" ADD CONSTRAINT "RecommendationItem_requestId_fkey" FOREIGN KEY ("requestId") REFERENCES "RecommendationRequest"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "RecommendationItem" ADD CONSTRAINT "RecommendationItem_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Interaction" ADD CONSTRAINT "Interaction_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Interaction" ADD CONSTRAINT "Interaction_movieId_fkey" FOREIGN KEY ("movieId") REFERENCES "Movie"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Interaction" ADD CONSTRAINT "Interaction_requestId_fkey" FOREIGN KEY ("requestId") REFERENCES "RecommendationRequest"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- Application invariants beyond Prisma's schema language.
ALTER TABLE "CatalogSnapshot" ADD CHECK ("id" = 1);
ALTER TABLE "User" ADD CHECK (email = lower(btrim(email)) AND email <> ''), ADD CHECK (btrim("displayName") <> '');
ALTER TABLE "Movie" ADD CHECK ("canonicalId" >= 0), ADD CHECK (btrim(title) <> ''),
 ADD CHECK ("runtimeMinutes" > 0), ADD CHECK ("ratingCount" >= 0), ADD CHECK ("ratingMean" BETWEEN 0 AND 10),
 ADD CHECK (year BETWEEN 1 AND 9999), ADD CHECK ("inTmdb" OR "inMovielens");
ALTER TABLE "ExternalMovieId" ADD CHECK (btrim(value) <> '');
ALTER TABLE "Genre" ADD CHECK (name = lower(btrim(name)) AND name <> '');
ALTER TABLE "Rating" ADD CHECK (value BETWEEN 0.5 AND 5 AND mod(value,0.5)=0);
ALTER TABLE "Review" ADD CHECK (btrim(content) <> '');
ALTER TABLE "Session" ADD CHECK ("expiresAt" > "createdAt"), ADD CHECK ("revokedAt" >= "createdAt");
ALTER TABLE "RecommendationItem" ADD CHECK (rank > 0);
ALTER TABLE "RecommendationRequest" ADD CHECK ("latencyMs" >= 0);
ALTER TABLE "PreferredLanguage" ADD CHECK (language ~ '^[a-z]{2,3}$');
