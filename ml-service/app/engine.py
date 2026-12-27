from .config import Settings


def load(settings: Settings):
    from src.inference.engine import RecommendationEngine

    return RecommendationEngine.from_artifacts(settings.artifact_dir)
