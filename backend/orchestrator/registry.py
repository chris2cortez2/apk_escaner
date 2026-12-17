"""Registro de adaptadores disponibles en este proceso.

Las reglas de selección (modelo principal, alternativos, umbrales, cuotas) se
leen de ai_configurations en la Fase 4. Aquí se aplica ya la regla de
seguridad: un adaptador externo nunca se usa si la organización no lo permite.
"""
from adapters.base import AIAdapter

_ADAPTERS: dict[str, AIAdapter] = {}


def register(adapter: AIAdapter) -> None:
    _ADAPTERS[adapter.key] = adapter


def unregister(key: str) -> None:
    _ADAPTERS.pop(key, None)


def usable(enabled_keys: set[str], allow_external: bool) -> list[AIAdapter]:
    return [a for k, a in _ADAPTERS.items()
            if k in enabled_keys and (a.kind == "local" or allow_external)]
