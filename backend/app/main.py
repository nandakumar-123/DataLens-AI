import asyncio
from contextlib import asynccontextmanager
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
async def _security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# Compress larger JSON/CSV payloads (profiles, correlations, previews) by ~75%
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Setup CORS cleanly outside route middleware so errors also keep CORS headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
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
