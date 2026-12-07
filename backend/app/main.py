import logging
import pathlib
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from .config import get_settings
from .database import Base, engine
from .limiter import limiter
from .routers import admin, auth, insight, memory

logging.basicConfig(level=logging.INFO, format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}')
log = logging.getLogger("memorymesh")
settings = get_settings()
settings.validate_production()
if settings.auto_create_tables:
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)

app = FastAPI(title="MemoryMesh X API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
              description="Conflict-aware long-term AI memory: decisions (CREATE/REPLACE/MODIFY/COEXIST/REJECT/PENDING_VERIFICATION), bitemporal history, provenance, confidence, graph, impact analysis.")
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_credentials=False, allow_methods=["*"], allow_headers=["*"])


def _err(status: int, code: str, message: str, extra=None):
    body = {"error": {"code": code, "message": message}}
    if extra:
        body["error"]["details"] = extra
    return JSONResponse(body, status_code=status)


@app.exception_handler(HTTPException)
async def http_exc(_: Request, exc: HTTPException):
    return _err(exc.status_code, "http_error", str(exc.detail))


@app.exception_handler(RequestValidationError)
async def val_exc(_: Request, exc: RequestValidationError):
    return _err(422, "validation_error", "Invalid input", [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()])


@app.exception_handler(RateLimitExceeded)
async def rate_exc(_: Request, exc: RateLimitExceeded):
    return _err(429, "rate_limited", "Too many requests, slow down")


@app.exception_handler(Exception)
async def any_exc(request: Request, exc: Exception):
    log.exception("unhandled error on %s", request.url.path)  # details stay in server logs only
    return _err(500, "internal_error", "Something went wrong. The incident was logged.")


for r in (admin.public, auth.router, memory.router, insight.router, admin.router):
    app.include_router(r)

_dist = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dist"
if settings.serve_frontend and _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (_dist / path).resolve()
        if path and f.is_file() and str(f).startswith(str(_dist)):
            return FileResponse(f)
        return FileResponse(_dist / "index.html")
