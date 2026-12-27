"""Database-independent request formats. IDs are canonical zero-based catalogue rows."""
from dataclasses import dataclass
from typing import TypedDict


class Recommendation(TypedDict):
    movie_id: int
    rank: int
    score: float
    strategy: str
    model_version: str


@dataclass(frozen=True)
class Interaction:
    movie_id: int
    rating: float
    timestamp: int


@dataclass(frozen=True)
class SimilarRequest:
    movie_id: int
    limit: int = 10


@dataclass(frozen=True)
class UserRequest:
    user_history: list[Interaction]
    user_id: int | None = None
    limit: int = 10


@dataclass(frozen=True)
class NewUserRequest:
    genres: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    favorites: tuple[int, ...] = ()
    limit: int = 10


def integer(value, lower, upper, name):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{name} must be an integer between {lower} and {upper}")
    return value


def terms(values):
    if not isinstance(values, (tuple, list)) or len(values) > 50 or any(
            not isinstance(x, str) or not x.strip() or len(x) > 100 for x in values):
        raise ValueError("Supply a list of up to 50 non-empty preferences")
    return {x.strip().casefold() for x in values}
