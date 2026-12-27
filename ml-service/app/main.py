import json
import logging
import re
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from .config import Settings
from .engine import load


class Live(BaseModel):
    status: Literal["live"] = "live"


class ModelInfo(BaseModel):
    status: Literal["ready", "pending", "missing", "error"]
    ready: bool
    version: str | None = None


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
        if cfg.load_model:
            if not (cfg.artifact_dir / "manifest.json").is_file():
                status = "missing"
            else:
                try:
                    candidate = load(cfg)
                    health = candidate.health()
                    if not health["ready"] or health["smoke"]:
                        raise ValueError("Invalid release")
                    version = health["version"]
                    app.state.engine = candidate
                    status = "ready"
                except Exception as exc:
                    log.error(
                        json.dumps({"event": "model_load_failed", "error": type(exc).__name__})
                    )
                    status = "error"
        app.state.info = ModelInfo(status=status, ready=status == "ready", version=version)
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
                }
            )
        )
        return response

    @app.get("/health/live")
    def live() -> Live:
        return Live()

    @app.get("/model/info")
    def info() -> ModelInfo:
        return app.state.info

    @app.get("/health/ready", response_model=ModelInfo, responses={503: {"model": ModelInfo}})
    def ready():
        model = app.state.info
        return JSONResponse(status_code=200 if model.ready else 503, content=model.model_dump())

    return app


app = create_app()
