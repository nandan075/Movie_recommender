import json
import logging
import re
from contextlib import asynccontextmanager
from time import perf_counter, time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.exceptions import HTTPException

from .config import Settings
from .engine import load


class Live(BaseModel):
    status: Literal["live"] = "live"


class ModelInfo(BaseModel):
    status: Literal["ready", "pending", "missing", "error"]
    ready: bool
    version: str | None = None
    movies: int | None = None
    catalogue_sha256: str | None = None
    preprocessing_sha256: str | None = None
    policies: dict[str, str] | None = None
    load_ms: float | None = None
    warmup_ms: float | None = None
    max_top_k: int | None = None
    startup_ms: float | None = None
    rss_mib: float | None = None
    peak_mib: float | None = None


MovieId = Annotated[int, Field(ge=0, le=2147483647)]


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Similar(Contract):
    movie_id: MovieId
    limit: int = Field(10, ge=1, le=50)


class Interaction(Contract):
    movie_id: MovieId
    rating: float = Field(ge=0.5, le=5, multiple_of=0.5)
    timestamp: int = Field(ge=0)

    @field_validator("timestamp")
    @classmethod
    def not_future(cls, value):
        if value > int(time()):
            raise ValueError("Future interaction")
        return value


class Personal(Contract):
    history: list[Interaction] = Field(max_length=500)
    genres: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(
        default_factory=list, max_length=12
    )
    languages: list[Annotated[str, Field(pattern=r"^[a-z]{2,3}$")]] = Field(
        default_factory=list, max_length=12
    )
    favorites: list[MovieId] = Field(default_factory=list, max_length=50)
    limit: int = Field(10, ge=1, le=50)


class Recommendation(Contract):
    movie_id: MovieId
    rank: int = Field(ge=1, le=50)
    score: float
    strategy: str = Field(min_length=1)
    model_version: str


class Ranked(Contract):
    items: list[Recommendation]
    catalogue_sha256: str
    preprocessing_sha256: str
    version: str


class Failure(BaseModel):
    statusCode: int
    message: str
    requestId: str


def create_app(settings: Settings | None = None):
    cfg = settings or Settings()
    log = logging.getLogger("cinematch.ml")
    log.setLevel({"log": "INFO", "warn": "WARNING"}.get(cfg.log_level, cfg.log_level.upper()))
    if not log.handlers:
        log.addHandler(logging.StreamHandler())
        log.propagate = False

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = None
        status = "pending"
        version = None
        details = {}
        if cfg.load_model:
            if not (cfg.artifact_dir / "manifest.json").is_file():
                status = "missing"
            else:
                try:
                    started = perf_counter()
                    candidate, manifest = load(cfg)
                    health = candidate.health()
                    if not health["ready"] or health["smoke"]:
                        raise ValueError("Invalid release")
                    # First access to mapped pages can exceed the API deadline after a restart.
                    loaded = perf_counter()
                    candidate.recommend_similar(0, limit=1)
                    candidate.recommend_for_user(
                        [dict(movie_id=i, rating=5, timestamp=1700000000 + i) for i in range(3)],
                        limit=1,
                    )
                    details["warmup_ms"] = round((perf_counter() - loaded) * 1000, 3)
                    version = health["version"]
                    try:
                        import psutil

                        details["startup_ms"] = round(
                            (time() - psutil.Process().create_time()) * 1000, 2
                        )
                    except ImportError:
                        pass
                    details = dict(
                        **details,
                        movies=health["movies"],
                        catalogue_sha256=manifest["identity"]["catalogue"],
                        preprocessing_sha256=manifest["identity"]["preprocessing"],
                        policies=manifest["selection"],
                        load_ms=round((loaded - started) * 1000, 3),
                        max_top_k=cfg.max_top_k,
                    )
                    app.state.engine = candidate
                    status = "ready"
                except Exception as exc:
                    log.error(
                        json.dumps({"event": "model_load_failed", "error": type(exc).__name__})
                    )
                    status = "error"
        app.state.info = ModelInfo(
            status=status, ready=status == "ready", version=version, **details
        )
        log.info(json.dumps({"event": "startup", "model": status}))
        try:
            yield
        finally:
            app.state.engine = None
            log.info(json.dumps({"event": "shutdown"}))

    app = FastAPI(
        title="CineMatch ML",
        lifespan=lifespan,
        docs_url=None if cfg.app_env == "production" else "/docs",
    )

    def failure(req, status, message):
        return JSONResponse(
            status_code=status,
            content=Failure(
                statusCode=status, message=message, requestId=req.state.request_id
            ).model_dump(),
        )

    @app.exception_handler(HTTPException)
    async def http_error(req: Request, exc: HTTPException):
        return failure(req, exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid(req: Request, exc: RequestValidationError):
        return failure(req, 422, "Invalid request")

    @app.middleware("http")
    async def correlation(req: Request, call_next):
        raw = req.headers.get("x-request-id", "")
        started = perf_counter()
        req.state.request_id = raw if re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", raw) else str(uuid4())
        try:
            response = await call_next(req)
        except Exception as exc:
            log.error(
                json.dumps(
                    {
                        "event": "request_failed",
                        "requestId": req.state.request_id,
                        "error": type(exc).__name__,
                    }
                )
            )
            response = failure(req, 500, "Internal server error")
        response.headers["x-request-id"] = req.state.request_id
        log.info(
            json.dumps(
                {
                    "requestId": req.state.request_id,
                    "path": req.url.path,
                    "status": response.status_code,
                    "duration_ms": round((perf_counter() - started) * 1000, 3),
                    "inference_ms": getattr(req.state, "inference_ms", None),
                }
            )
        )
        return response

    @app.get("/health/live")
    def live() -> Live:
        return Live()

    @app.get("/model/info", response_model_exclude_unset=True)
    def info() -> ModelInfo:
        result = app.state.info
        if result.startup_ms is None:
            return result
        import psutil

        mem = psutil.Process().memory_info()
        peak = getattr(mem, "peak_wset", None)
        if peak is None:
            import resource

            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        return result.model_copy(
            update={"rss_mib": round(mem.rss / 2**20, 2), "peak_mib": round(peak / 2**20, 2)}
        )

    @app.get("/health/ready", response_model=ModelInfo, responses={503: {"model": ModelInfo}})
    def ready():
        model = app.state.info
        return JSONResponse(
            status_code=200 if model.ready else 503, content=model.model_dump(exclude_unset=True)
        )

    def recommend(payload, req, res):
        engine = app.state.engine
        info = app.state.info
        if payload.limit > cfg.max_top_k:
            raise HTTPException(422, "Limit exceeds configured maximum")
        if engine is None or not info.ready:
            raise HTTPException(503, "Inference unavailable")
        similar = isinstance(payload, Similar)
        ids = {payload.movie_id} if similar else {x.movie_id for x in payload.history}
        onboarding = not similar and (payload.genres or payload.languages or payload.favorites)
        if onboarding:
            if payload.history:
                raise HTTPException(422, "Onboarding requires empty history")
            ids.update(payload.favorites)
        if any(i >= info.movies for i in ids):
            raise HTTPException(404, "Unknown canonical movie ID")
        started = perf_counter()
        if similar:
            rows = engine.recommend_similar(payload.movie_id, limit=payload.limit)
        elif onboarding:
            rows = engine.recommend_for_new_user(
                genres=payload.genres,
                languages=payload.languages,
                favorites=payload.favorites,
                limit=payload.limit,
            )
        else:
            rows = engine.recommend_for_user(
                [x.model_dump() for x in payload.history], limit=payload.limit
            )
        req.state.inference_ms = round((perf_counter() - started) * 1000, 4)
        res.headers["Server-Timing"] = f"inference;dur={req.state.inference_ms}"
        ranked = Ranked(
            items=rows,
            catalogue_sha256=info.catalogue_sha256,
            preprocessing_sha256=info.preprocessing_sha256,
            version=info.version,
        )
        if len(rows) > payload.limit:
            raise RuntimeError("Engine exceeded limit")
        for rank, item in enumerate(ranked.items, 1):
            if (
                item.movie_id in ids
                or item.rank != rank
                or item.movie_id >= info.movies
                or item.model_version != info.version
            ):
                raise RuntimeError("Inconsistent engine output")
            ids.add(item.movie_id)
        return ranked

    errors = {n: {"model": Failure} for n in (404, 422, 500, 503)}

    @app.post("/recommendations/similar", responses=errors)
    def similar(payload: Similar, req: Request, res: Response) -> Ranked:
        return recommend(payload, req, res)

    @app.post("/recommendations/personal", responses=errors)
    def personal(payload: Personal, req: Request, res: Response) -> Ranked:
        return recommend(payload, req, res)

    return app


app = create_app()
