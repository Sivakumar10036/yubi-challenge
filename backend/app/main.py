"""FastAPI application entrypoint."""

import logging
import time
import uuid

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import PayloadTooLargeError, register_exception_handlers
from app.core.logging import configure_logging
from app.core.metrics import (
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    render_prometheus_metrics,
)
from app.core.redis_client import check_rate_limit, check_redis_connectivity
from app.db.session import check_database_connectivity, get_db

logger = logging.getLogger("voxguard.api")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Enterprise AI Voice Agent Safety & Invariant Verification Platform",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context_and_size_limit(request: Request, call_next):
        active_settings = get_settings()
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id

        if active_settings.RATE_LIMIT_PER_MINUTE > 0 and request.url.path.startswith(active_settings.API_V1_PREFIX):
            client_ip = request.client.host if request.client else "unknown"
            if not check_rate_limit(f"{client_ip}:{request.url.path}", active_settings.RATE_LIMIT_PER_MINUTE):
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Rate limit exceeded. Please retry shortly.",
                            "details": None,
                            "request_id": request_id,
                        }
                    },
                )

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > active_settings.MAX_REQUEST_SIZE_BYTES:
                    exc = PayloadTooLargeError(
                        f"Request body exceeds limit of {active_settings.MAX_REQUEST_SIZE_BYTES} bytes."
                    )
                    return JSONResponse(
                        status_code=exc.status_code,
                        content={
                            "error": {
                                "code": exc.code,
                                "message": exc.message,
                                "details": None,
                                "request_id": request_id,
                            }
                        },
                    )
            except ValueError:
                pass

        start = time.perf_counter()
        response = await call_next(request)
        elapsed_seconds = time.perf_counter() - start
        duration_ms = round(elapsed_seconds * 1000, 2)
        response.headers["X-Request-ID"] = request_id

        route = request.scope.get("route")
        metric_path = getattr(route, "path", request.url.path)
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            path=metric_path,
            status_code=str(response.status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            path=metric_path,
        ).observe(elapsed_seconds)

        logger.info(
            f"HTTP request completed in {duration_ms}ms",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
            },
        )
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)

    @app.get("/health", tags=["Operations"], summary="Service, database, and Redis health probe")
    def health(db: Session = Depends(get_db)):
        redis_status = check_redis_connectivity()
        try:
            check_database_connectivity(db)
            return {
                "status": "ok",
                "service": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "database": "connected",
                "redis": redis_status,
            }
        except Exception:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "degraded",
                    "service": settings.APP_NAME,
                    "version": settings.APP_VERSION,
                    "database": "unavailable",
                    "redis": redis_status,
                },
            )

    @app.get("/metrics", tags=["Operations"], summary="Prometheus metrics exposition")
    def metrics() -> Response:
        payload, content_type = render_prometheus_metrics()
        return Response(content=payload, media_type=content_type)

    return app


app = create_app()
