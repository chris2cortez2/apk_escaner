"""Errores de la API con forma {code, message, details}."""
from fastapi import Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def not_found(what: str) -> AppError:
    return AppError(404, "not_found", f"{what} no encontrado")


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status,
                        content={"code": exc.code, "message": exc.message, "details": exc.details})
