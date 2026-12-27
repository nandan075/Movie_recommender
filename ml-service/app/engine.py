from .config import Settings
from .release import approved, validate_engine


def load(settings: Settings):
    manifest = approved(settings.artifact_dir)
    from src.inference.engine import RecommendationEngine

    engine = RecommendationEngine.from_artifacts(settings.artifact_dir)
    validate_engine(engine, manifest)
    return engine, manifest
