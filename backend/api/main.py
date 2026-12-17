"""Aplicación FastAPI de ALBY SmartScan."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routers import ai, catalog, dashboard, documents, files, google, jobs, orders, system, users
from core.config import get_settings
from core.db import close_pool, open_pool
from core.errors import AppError, app_error_handler


@asynccontextmanager
async def lifespan(_: FastAPI):
    await open_pool()
    yield
    await close_pool()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="ALBY SmartScan API", version="0.2.0", lifespan=lifespan,
                  docs_url="/api/docs" if s.environment != "production" else None,
                  openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key"])
    app.add_exception_handler(AppError, app_error_handler)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={
            "code": "validation_error", "message": "Datos inválidos",
            "details": {"errors": [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]}})

    for r in (system, dashboard, documents, jobs, orders, catalog, ai, google, files, users):
        app.include_router(r.router, prefix="/api/v1")
    return app


app = create_app()


def run() -> None:
    import uvicorn
    uvicorn.run("api.main:app", host="0.0.0.0", port=8000, proxy_headers=True)
