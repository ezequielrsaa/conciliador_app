"""Regresión contra los reportes reales de oct y nov 2026 (validados con la plantilla Excel).

Los reportes NO están en el repo (datos de socios). Para correr estos tests, definí:
    CONCILIADOR_DATOS=C:\\DEV\\sp_conciliacion
con estos archivos adentro:
    PROCESADOR MP COMISION CADENA 0 11-2026.xlsx, REPORTE BC 11-2026.xlsx,
    OCT/PROCESADOR MP COMISION CADENA 0 10-2026.xlsx, REPORTE BC 10-26.xlsx (en OCT/ o en la raíz)
Sin la variable, se saltean.
"""
import os
from pathlib import Path

import pytest

from app.conciliacion import conciliar_archivos, FALTA_EN_BC, OK, DIFERENCIA
from app.conciliacion.sedes import sede_de

BASE = os.environ.get("CONCILIADOR_DATOS")
pytestmark = pytest.mark.skipif(not BASE, reason="CONCILIADOR_DATOS no definida")


def buscar(*nombres):
    for n in nombres:
        p = Path(BASE) / n
        if p.exists():
            return p
    pytest.skip(f"No se encontró ninguno de {nombres}")


def test_noviembre_2026():
    r = conciliar_archivos(
        buscar("PROCESADOR MP COMISION CADENA 0 11-2026.xlsx"),
        buscar("REPORTE BC 11-2026.xlsx"),
    )
    assert r.totales_mp.cantidad == 14461
    assert r.totales_bc_mp_cadena0.cantidad == 14448
    assert r.conteo_estados_mp == {OK: 14448, DIFERENCIA: 0, FALTA_EN_BC: 13}
    assert r.faltan_en_mp == 0
    assert r.alertas_comision == 33
    assert r.exceso_comision == pytest.approx(328090)
    faltan = [x for x in r.excepciones if x["tipo"] == FALTA_EN_BC]
    assert sum(x["Precio Final"] for x in faltan) == pytest.approx(765800)
    assert {x["Negocio vendedor"] for x in faltan} == {"SportClub Banco Nación"}
    # Regla de sede (app/conciliacion/sedes.py): los 13 son de Banco Nación aunque `Negocio` diga otra cosa.
    assert {sede_de(x["Negocio vendedor"], x["Negocio"]) for x in faltan} == {"SportClub Banco Nación"}


def test_octubre_2026():
    r = conciliar_archivos(
        buscar("OCT/PROCESADOR MP COMISION CADENA 0 10-2026.xlsx", "PROCESADOR MP COMISION CADENA 0 10-2026.xlsx"),
        buscar("OCT/REPORTE BC 10-26.xlsx", "REPORTE BC 10-26.xlsx", "OCT/REPORTE BC 10-2026.xlsx"),
    )
    assert r.totales_mp.cantidad == 13588
    assert r.totales_mp.monto_recibido == pytest.approx(984424086.68)
    assert r.conteo_estados_mp == {OK: 13588, DIFERENCIA: 0, FALTA_EN_BC: 0}
    assert r.faltan_en_mp == 0
    assert r.alertas_comision == 39
    assert r.exceso_comision == pytest.approx(363910)


def _mes_alertas(periodo, r):
    """MesAlertas a partir del resultado del motor (mismo contenido que el repositorio lee de la base)."""
    from datetime import date
    from app.alertas import MesAlertas
    from app.conciliacion.sedes import faltantes_por_sede
    exc = [{"tipo": x["tipo"], "negocio_vendedor": x.get("Negocio vendedor"), "negocio": x.get("Negocio"),
            "precio_final": x.get("Precio Final")} for x in r.excepciones]
    comision = {n["negocio"]: (n["alerta_comision_cantidad"], n["alerta_comision_monto"])
                for n in r.por_negocio if n["alerta_comision_cantidad"] > 0}
    return MesAlertas(date(*periodo, 1), r.totales_mp.cantidad, faltantes_por_sede(exc), comision)


def test_alertas_noviembre_2026():
    from app.alertas import generar_alertas
    oct_ = _mes_alertas((2026, 10), conciliar_archivos(
        buscar("OCT/PROCESADOR MP COMISION CADENA 0 10-2026.xlsx", "PROCESADOR MP COMISION CADENA 0 10-2026.xlsx"),
        buscar("OCT/REPORTE BC 10-26.xlsx", "REPORTE BC 10-26.xlsx", "OCT/REPORTE BC 10-2026.xlsx")))
    nov = _mes_alertas((2026, 11), conciliar_archivos(
        buscar("PROCESADOR MP COMISION CADENA 0 11-2026.xlsx"), buscar("REPORTE BC 11-2026.xlsx")))
    assert generar_alertas(oct_, []) == []
    alertas = generar_alertas(nov, [oct_])
    assert [(a.regla, a.negocio) for a in alertas] == [
        ("faltantes_sede_nueva", "SportClub Banco Nación"),
        ("comision_persistente", "SportClub Chango Más Talleres"),
        ("comision_persistente", "SportClub Villanueva"),
        ("comision_persistente", "SportClub Platense"),
        ("comision_persistente", "SportClub Pacheco"),
    ]
    assert alertas[0].datos == {"cantidad": 13, "monto": 765800.0, "meses_previos": 1}
    assert "Concentra el 78 % del exceso del mes." in alertas[1].mensaje
