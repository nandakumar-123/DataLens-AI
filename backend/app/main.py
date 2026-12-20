import asyncio
from collections import deque
from contextlib import asynccontextmanager
import time
import anyio.to_thread
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.config.config import settings
from app.database.database import Base, engine, get_db, ensure_schema_migrations
from app.api import datasets, analysis
from app.api.routes import connectors

# Create database tables and apply safe additive migrations
Base.metadata.create_all(bind=engine)
ensure_schema_migrations()

# Bounded semaphore protecting laptop/server RAM during simultaneous heavy CPU endpoints
_HEAVY_OP_SEM = asyncio.Semaphore(24)
_HEAVY_PATH_SUFFIXES = ("/agent-7/train", "/agent-7/predict-batch", "/agent-4/analyze", "/datasets/upload", "/import")

# Lightweight in-memory sliding-window per-IP rate limiter (bounded keys to avoid RAM growth)
_RATE_WINDOW_SEC = 60.0
_RATE_LIMIT_SENSITIVE = 60
_RATE_LIMIT_GENERAL = 300
_SENSITIVE_PATH_MARKERS = (
    "/datasets/upload",
    "/datasets/collect-web",
    "/connectors/upload-sqlite",
    "/agent-7/train",
    "/agent-7/improve",
    "/agent-7/predict-batch",
    "/agent-8/notebook-run",
    "/agent-8/notebook-chat",
    "/agent-8/chat",
    "/agent-4/analyze",
    "/agent-4/ask",
    "/nl-sql",
    "/query",
)
_RATE_BUCKETS: dict[str, deque[float]] = {}
_RATE_MAX_KEYS = 2048


def _check_rate_limit(client_ip: str, path: str) -> int:
    """Returns 0 if allowed, or retry-after seconds if the sliding-window limit is exceeded."""
    is_sensitive = any(m in path for m in _SENSITIVE_PATH_MARKERS)
    limit = _RATE_LIMIT_SENSITIVE if is_sensitive else _RATE_LIMIT_GENERAL
    bucket_key = f"{client_ip}:{'s' if is_sensitive else 'g'}"
    now = time.monotonic()
    cutoff = now - _RATE_WINDOW_SEC
    if len(_RATE_BUCKETS) > _RATE_MAX_KEYS:
        stale_keys = [k for k, dq in _RATE_BUCKETS.items() if not dq or dq[-1] < cutoff]
        for k in stale_keys:
            _RATE_BUCKETS.pop(k, None)
        if len(_RATE_BUCKETS) > _RATE_MAX_KEYS:
            _RATE_BUCKETS.clear()
    dq = _RATE_BUCKETS.setdefault(bucket_key, deque())
    while dq and dq[0] < cutoff:
        dq.popleft()
    if len(dq) >= limit:
        retry_after = max(1, int(_RATE_WINDOW_SEC - (now - dq[0])) + 1)
        return retry_after
    dq.append(now)
    return 0


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    try:
        limiter = anyio.to_thread.current_default_thread_limiter()
        limiter.total_tokens = 128
    except Exception:
        pass
    yield


app = FastAPI(
    title="DataLens AI API",
    description="Backend API for DataLens AI automated data analysis platform",
    version="0.1.0",
    lifespan=_lifespan,
)


@app.middleware("http")
async def _overload_and_heavy_op_guard(request: Request, call_next):
    path = request.url.path
    if any(sfx in path for sfx in _HEAVY_PATH_SUFFIXES):
        try:
            await asyncio.wait_for(_HEAVY_OP_SEM.acquire(), timeout=2.0)
        except asyncio.TimeoutError:
            return JSONResponse(
                status_code=503,
                headers={"Retry-After": "2"},
                content={"detail": "Server busy handling heavy workloads. Please retry shortly."},
            )
        try:
            return await call_next(request)
        finally:
            _HEAVY_OP_SEM.release()
    return await call_next(request)


@app.middleware("http")
async def _rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/") or path.startswith("/api/health"):
        return await call_next(request)
    client_ip = (request.client.host if request.client else "unknown") or "unknown"
    retry_after = _check_rate_limit(client_ip, path)
    if retry_after > 0:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(retry_after)},
            content={"detail": "Rate limit exceeded. Please slow down and retry shortly."},
        )
    return await call_next(request)


@app.middleware("http")
async def _security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    return response


# Compress larger JSON/CSV payloads (profiles, correlations, previews) by ~75%
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Setup CORS cleanly outside route middleware so errors also keep CORS headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=r"^https://datalens(?:-[a-z0-9-]+)?\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Session-Token", "X-Requested-With"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(Exception)
async def _global_exception_handler(_request: Request, _exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error."},
    )


app.include_router(datasets.router)
app.include_router(analysis.router)
app.include_router(connectors.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/health/db")
def health_check_db(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=500, detail="Database connection failed")
