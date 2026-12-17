"""Interfaz común que implementa cada motor de IA (Fase 4 agrega los motores reales).

El backend solo conoce esta interfaz: cambiar PaddleOCR por otro motor es
registrar otro adaptador, no modificar la API ni el worker.
"""
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

TaskType = Literal["ocr", "vision", "context", "alby"]


@dataclass(frozen=True)
class Crop:
    """Recorte de una celda o zona, en PNG/JPEG."""
    key: str
    image: bytes
    field_key: str
    row_index: int = -1
    hint: str | None = None       # tipo esperado: 'number', 'text', 'unit'...


@dataclass
class Recognition:
    text: str | None
    confidence: float | None      # confianza cruda del motor; se calibra antes de usarla
    alternatives: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Availability:
    available: bool
    detail: str = ""


@runtime_checkable
class AIAdapter(Protocol):
    key: str                      # 'paddleocr', 'trocr', ...
    kind: Literal["local", "external"]
    tasks: frozenset[TaskType]

    async def check_availability(self) -> Availability: ...
    async def recognize_text(self, crop: Crop) -> Recognition: ...
    async def analyze_image(self, image: bytes) -> dict: ...
    async def interpret_document(self, fields: list[dict], catalog: dict) -> list[dict]: ...
    async def validate_result(self, field: dict) -> dict: ...


class NotSupported(Exception):
    """El adaptador no implementa esa tarea."""
