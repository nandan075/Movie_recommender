"""Catalogue lookup and CPU inference through the original ranking engine."""

from dataclasses import dataclass
from pathlib import Path
from time import time

import pandas as pd

from cinematch.release import approved, validate_engine
from src.inference.engine import RecommendationEngine
from src.inference.schemas import Interaction, Recommendation, integer


@dataclass(frozen=True)
class Movie:
    movie_id: int
    title: str
    original_title: str
    year: int | None
    language: str
    genres: tuple[str, ...]
    has_collaborative_training: bool


class CineMatch:
    """Run the exact Notebook 08 policies with trusted, verified local artifacts."""

    def __init__(self, engine: RecommendationEngine):
        self._engine = engine

    @classmethod
    def from_artifacts(cls, artifact_dir: str | Path) -> "CineMatch":
        root = Path(artifact_dir)
        if not (root / "manifest.json").is_file():
            raise FileNotFoundError(
                f"Missing {root / 'manifest.json'}. Assemble the reviewed Notebook 08 bundle first."
            )
        manifest = approved(root)
        engine = RecommendationEngine.from_artifacts(root)
        validate_engine(engine, manifest)
        return cls(engine)

    @classmethod
    def from_pretrained(
        cls,
        repo_id: str,
        *,
        revision: str,
        cache_dir: str | Path | None = None,
        local_files_only: bool = False,
    ) -> "CineMatch":
        """Load from an authorized Hub model repository at a full immutable commit SHA."""
        from cinematch.hub import model_directory

        directory = model_directory(
            repo_id, revision, cache_dir=cache_dir, local_files_only=local_files_only
        )
        return cls.from_artifacts(directory)

    @property
    def version(self) -> str:
        return self._engine.config["version"]

    @property
    def catalogue_size(self) -> int:
        return len(self._engine.base.catalogue)

    @property
    def _catalogue(self) -> pd.DataFrame:
        return self._engine.base.catalogue

    def get_movie(self, movie_id: int) -> Movie:
        row = self._catalogue.iloc[integer(movie_id, 0, self.catalogue_size - 1, "movie_id")]
        return Movie(
            movie_id=int(row.movie_id),
            title=row.title,
            original_title=row.original_title,
            year=int(row.year) if pd.notna(row.year) else None,
            language=row.original_language,
            genres=tuple(row.genres),
            has_collaborative_training=not bool(self._engine.cold[movie_id]),
        )

    def search_movies(self, query: str, top_k: int = 10) -> list[Movie]:
        """Find literal title matches, ordered by exact, prefix, then substring match."""
        integer(top_k, 1, 50, "top_k")
        if not isinstance(query, str) or not (query := query.strip()) or len(query) > 200:
            raise ValueError("query must be a non-empty title of at most 200 characters")
        catalogue = self._catalogue
        title = catalogue["title"].str.contains(query, case=False, regex=False, na=False)
        original = catalogue["original_title"].str.contains(
            query, case=False, regex=False, na=False
        )
        matches = catalogue.loc[title | original, ["movie_id", "title", "original_title"]]
        term = query.casefold()
        ids = []
        for movie_id, primary, alternate in matches.itertuples(index=False, name=None):
            titles = [text.casefold() for text in (primary, alternate) if isinstance(text, str)]
            priority = 0 if term in titles else 1 if any(t.startswith(term) for t in titles) else 2
            ids.append((priority, int(movie_id)))
        return [self.get_movie(movie_id) for _, movie_id in sorted(ids)[:top_k]]

    def recommend_movie(self, movie_id: int, top_k: int = 10) -> list[Recommendation]:
        return self._engine.recommend_similar(movie_id, limit=top_k)

    def recommend_user(
        self,
        ratings: list[Interaction | dict],
        top_k: int = 10,
        *,
        user_id: int | None = None,
    ) -> list[Recommendation]:
        if not isinstance(ratings, (list, tuple)) or len(ratings) > 100_000:
            raise ValueError("Expected a sequence of up to 100,000 ratings")
        now = int(time())
        history = [
            {"timestamp": now, **rating} if isinstance(rating, dict) else rating
            for rating in ratings
        ]
        return self._engine.recommend_for_user(history, limit=top_k, user_id=user_id)

    def recommend_new_user(
        self, *, genres=(), languages=(), favorites=(), top_k: int = 10
    ) -> list[Recommendation]:
        return self._engine.recommend_for_new_user(
            genres=genres, languages=languages, favorites=favorites, limit=top_k
        )
