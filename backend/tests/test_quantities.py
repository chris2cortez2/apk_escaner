"""Regla lab/planta con valores reales leídos de dos Órdenes de Proceso de ALBY."""
from decimal import Decimal as D

import pytest

from domain.quantities import (
    check_plant_quantity,
    infer_bath_liters,
    parse_bath_liters,
    parse_decimal,
    parse_unit,
)


@pytest.mark.parametrize("text,expected", [
    ("0,08", D("0.08")), ("0.08", D("0.08")), (" 16.400 ", D("16.400")), ("5", D("5")),
    ("", None), ("abc", None), ("1.2.3", None), (None, None), ("0,00010", D("0.00010")),
])
def test_parse_decimal(text, expected):
    assert parse_decimal(text) == expected


def test_bath_thousands_separator():
    assert parse_bath_liters("1.640") == D("1640")
    assert parse_bath_liters("1,640") == D("1640")
    assert parse_bath_liters("1640") == D("1640")
    assert parse_bath_liters("12.5") == D("12.5")


@pytest.mark.parametrize("text,unit", [("g/L", "g_l"), ("g/l", "g_l"), ("%", "percent"), ("%/l", None), ("", None)])
def test_parse_unit(text, unit):
    assert parse_unit(text) == unit


# Orden 1: Kgs 205, Baño 1 640 L
@pytest.mark.parametrize("lab,unit,plant", [
    ("0.08", "g_l", "0.131"),    # Antifoam K50
    ("0.5", "g_l", "0.820"),     # Textopon
    ("10", "g_l", "16.400"),     # Agua oxigenada
    ("0.8", "percent", "1.640"), # % sobre kgs
    ("3.5", "g_l", "5.740"),
    ("5", "percent", "10.250"),
    ("1", "percent", "2.050"),
])
def test_real_order_rows_match(lab, unit, plant):
    r = check_plant_quantity(D(lab), unit, D(plant), weight_kg=D("205"), bath_l=D("1640"))
    assert r.status == "ok", r


def test_misread_digit_is_flagged():
    # 16.400 leído como 76.400 por el OCR
    r = check_plant_quantity(D("10"), "g_l", D("76.400"), weight_kg=D("205"), bath_l=D("1640"))
    assert r.status == "mismatch"
    assert r.expected == D("16.4")


def test_missing_bath_gives_no_data():
    assert check_plant_quantity(D("0.5"), "g_l", D("0.720"), D("180"), None).status == "no_data"


def test_infer_bath_from_second_order():
    # Orden 2 (Baño vacío): 0,08 -> 0,115 ; 0,5 -> 0,720 ; 0,15 -> 0,216  => ~1 440 L
    est = infer_bath_liters([(D("0.08"), D("0.115")), (D("0.5"), D("0.720")), (D("0.15"), D("0.216"))])
    assert est is not None and abs(est - D("1440")) <= 10


def test_infer_bath_refuses_inconsistent_rows():
    assert infer_bath_liters([(D("0.5"), D("0.720")), (D("0.5"), D("1.000"))]) is None
    assert infer_bath_liters([(D("0.5"), D("0.720"))]) is None
