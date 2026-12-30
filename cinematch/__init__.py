"""Standalone access to the reviewed CineMatch Notebook 08 model."""

from cinematch.model import CineMatch, Movie
from src.inference.schemas import Interaction, Recommendation

__all__ = ["CineMatch", "Interaction", "Movie", "Recommendation"]
