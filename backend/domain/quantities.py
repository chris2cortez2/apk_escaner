"""Reglas de negocio de la Orden de Proceso de ALBY.

La cantidad en planta se deriva de la de laboratorio:
- unidad g/L:  planta_kg = lab * baño_L / 1000
- unidad %:    planta_kg = lab * kgs / 100

Estas funciones NO completan datos: solo comprueban coherencia o proponen un
valor que el usuario debe confirmar.
"""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

_NUM = re.compile(r"^[+-]?\d+([.,]\d+)?$")

DEFAULT_ABS_TOL_KG = Decimal("0.002")
DEFAULT_REL_TOL = Decimal("0.02")


def parse_decimal(text: str | None) -> Decimal | None:
    """Convierte '0,08', '0.08', ' 1.640 ' en Decimal. Devuelve None si no es un número limpio.

    Un solo separador se toma como decimal ('1.640' -> 1.640), que es como se
    escriben los litros y kilos en los formularios ('Baño: 1.640' = 1 640 L se
    resuelve con parse_bath_liters, que conoce el contexto).
    """
    if text is None:
        return None
    t = text.strip().replace(" ", "")
    if not t or not _NUM.match(t):
        return None
    try:
        return Decimal(t.replace(",", "."))
    except InvalidOperation:
        return None


def parse_bath_liters(text: str | None) -> Decimal | None:
    """'1.640' o '1,640' en el campo Baño significa 1 640 litros (separador de miles).

    Regla: si hay exactamente 3 dígitos después del separador y el resultado
    sería menor que 10 L, se interpreta como miles. Cualquier otro caso se
    devuelve tal cual. El resultado se muestra al usuario para confirmar.
    """
    value = parse_decimal(text)
    if value is None or text is None:
        return None
    m = re.match(r"^\s*(\d{1,3})[.,](\d{3})\s*$", text)
    if m and value < 10:
        return Decimal(m.group(1) + m.group(2))
    return value


def parse_unit(text: str | None) -> str | None:
    """Normaliza la unidad manuscrita. Ambigua -> None (va a revisión)."""
    if not text:
        return None
    t = text.lower().replace(" ", "")
    if t in {"%", "pct", "percent"}:
        return "percent"
    if t in {"g/l", "gl", "g_l", "grl", "gr/l", "g/lt"}:
        return "g_l"
    return None


def expected_plant_kg(lab_qty: Decimal, unit: str, weight_kg: Decimal | None,
                      bath_l: Decimal | None) -> Decimal | None:
    if unit == "g_l":
        return None if bath_l is None else lab_qty * bath_l / Decimal(1000)
    if unit == "percent":
        return None if weight_kg is None else lab_qty * weight_kg / Decimal(100)
    return None


@dataclass(frozen=True)
class CheckResult:
    status: str                 # 'ok' | 'mismatch' | 'no_data'
    expected: Decimal | None
    difference: Decimal | None


def check_plant_quantity(lab_qty: Decimal | None, unit: str | None, plant_kg: Decimal | None,
                         weight_kg: Decimal | None, bath_l: Decimal | None,
                         abs_tol: Decimal = DEFAULT_ABS_TOL_KG,
                         rel_tol: Decimal = DEFAULT_REL_TOL) -> CheckResult:
    if lab_qty is None or unit is None or plant_kg is None:
        return CheckResult("no_data", None, None)
    exp = expected_plant_kg(lab_qty, unit, weight_kg, bath_l)
    if exp is None:
        return CheckResult("no_data", None, None)
    diff = abs(plant_kg - exp)
    tol = max(abs_tol, exp * rel_tol)
    return CheckResult("ok" if diff <= tol else "mismatch", exp, diff)


def infer_bath_liters(rows: list[tuple[Decimal, Decimal]]) -> Decimal | None:
    """Propone el baño (L) a partir de filas g/L (lab, planta_kg) coherentes entre sí.

    Devuelve None si hay menos de 2 filas o si discrepan más de un 3 %.
    """
    estimates = [plant * 1000 / lab for lab, plant in rows if lab and lab > 0]
    if len(estimates) < 2:
        return None
    lo, hi = min(estimates), max(estimates)
    if (hi - lo) / hi > Decimal("0.03"):
        return None
    return (sum(estimates) / len(estimates)).quantize(Decimal("1"))
