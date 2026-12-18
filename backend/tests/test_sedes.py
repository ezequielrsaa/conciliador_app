"""Regla de sede de los faltantes (app/conciliacion/sedes.py).

Los mismos casos deberían valer para frontend/src/lib/sedes.ts: la regla está en los dos lados.
"""
from decimal import Decimal

import pytest

from app.conciliacion import ALERTA_COMISION, DIFERENCIA, FALTA_EN_BC, FALTA_EN_MP
from app.conciliacion.sedes import SIN_SEDE, FaltantesSede, faltantes_por_sede, sede_de


@pytest.mark.parametrize("vendedor, negocio, esperado", [
    ("SportClub Banco Nación", "Sportclub Cadena", "SportClub Banco Nación"),  # caso real de nov 2026
    ("  Sede A  ", "Sede B", "Sede A"),          # recorta espacios
    (None, "Sede B", "Sede B"),                  # vendedor vacío → negocio
    ("", "Sede B", "Sede B"),
    ("   ", "Sede B", "Sede B"),
    (float("nan"), "Sede B", "Sede B"),          # celda vacía leída por pandas
    (None, None, SIN_SEDE),
    ("", float("nan"), SIN_SEDE),
])
def test_sede_de(vendedor, negocio, esperado):
    assert sede_de(vendedor, negocio) == esperado


def exc(tipo, vendedor, negocio, precio):
    return {"tipo": tipo, "negocio_vendedor": vendedor, "negocio": negocio, "precio_final": precio}


def test_faltantes_por_sede_agrupa_ordena_y_filtra_tipo():
    filas = [
        exc(FALTA_EN_BC, "Sede B ", "Cadena", 100),
        exc(FALTA_EN_BC, "Sede A", "Cadena", 50),
        exc(FALTA_EN_BC, None, "Sede C", 30),
        exc(FALTA_EN_BC, "", "Sede B", 20),
        exc(FALTA_EN_BC, "Sede A", "X", Decimal("60.50")),   # psycopg devuelve Decimal
        exc(FALTA_EN_MP, "Sede A", "X", 999),                # otro tipo: no entra por defecto
        exc(ALERTA_COMISION, "Sede Z", "Z", 999),
        exc(DIFERENCIA, "Sede Z", "Z", 999),
    ]
    assert faltantes_por_sede(filas) == [
        FaltantesSede("Sede B", 2, 120.0),
        FaltantesSede("Sede A", 2, 110.5),
        FaltantesSede("Sede C", 1, 30.0),
    ]


def test_faltantes_por_sede_varios_tipos_y_precio_vacio():
    filas = [exc(FALTA_EN_BC, "Sede A", None, 10), exc(FALTA_EN_MP, "Sede A", None, None),
             exc(FALTA_EN_MP, None, None, 5)]
    assert faltantes_por_sede(filas, tipos=(FALTA_EN_BC, FALTA_EN_MP)) == [
        FaltantesSede("Sede A", 2, 10.0), FaltantesSede(SIN_SEDE, 1, 5.0)]


def test_empate_de_monto_ordena_por_nombre():
    filas = [exc(FALTA_EN_BC, "Sede B", None, 10), exc(FALTA_EN_BC, "Sede A", None, 10)]
    assert [g.sede for g in faltantes_por_sede(filas)] == ["Sede A", "Sede B"]


def test_sin_faltantes():
    assert faltantes_por_sede([]) == []
