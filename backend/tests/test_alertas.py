"""Reglas de alertas (app/alertas.py): puras, sin base."""
from datetime import date

import pytest

from app import alertas as al
from app.alertas import MesAlertas, generar_alertas
from app.conciliacion.sedes import FaltantesSede


def mes(a, m, cobros=1000, faltantes=(), comision=None):
    """faltantes: [(sede, cantidad, monto)]; comision: {negocio: (cantidad, monto)}."""
    return MesAlertas(date(a, m, 1), cobros, [FaltantesSede(*f) for f in faltantes], dict(comision or {}))


def reglas(alertas):
    return [a.regla for a in alertas]


# --- faltantes_sede_nueva ------------------------------------------------------------------------
def test_sede_nueva_caso_noviembre():
    oct_ = mes(2026, 10)
    nov = mes(2026, 11, faltantes=[("SportClub Banco Nación", 13, 765800)])
    [a] = al.faltantes_sede_nueva(nov, [oct_])
    assert a.negocio == "SportClub Banco Nación"
    assert a.mensaje == ("13 cobros de MP no aparecen en el Reporte BC ($765.800). "
                         "En el mes anterior cargado esta sede no había tenido faltantes.")
    assert a.datos == {"cantidad": 13, "monto": 765800, "meses_previos": 1}


def test_sede_nueva_sin_historia_no_dispara():
    assert al.faltantes_sede_nueva(mes(2026, 11, faltantes=[("A", 1, 10)]), []) == []


def test_sede_que_ya_tuvo_faltantes_no_dispara_y_otra_si():
    previos = [mes(2026, 8, faltantes=[("A", 2, 50)]), mes(2026, 9), mes(2026, 10)]
    actual = mes(2026, 11, faltantes=[("B", 1, 70), ("A", 1, 30)])
    [a] = al.faltantes_sede_nueva(actual, previos)
    assert a.negocio == "B"
    assert a.mensaje.startswith("1 cobro de MP no aparece en el Reporte BC ($70). En los 3 meses anteriores")


def test_sede_nueva_ventana_de_12_meses():
    hace_13 = mes(2025, 10, faltantes=[("A", 1, 10)])           # fuera de la ventana
    previos = [hace_13] + [mes(2025, m) for m in range(11, 13)] + [mes(2026, m) for m in range(1, 11)]
    [a] = al.faltantes_sede_nueva(mes(2026, 11, faltantes=[("A", 1, 10)]), previos)
    assert "En los últimos 12 meses" in a.mensaje


def test_mes_posterior_no_cuenta_como_historia():
    posterior = mes(2026, 12, faltantes=[("A", 1, 10)])
    [a] = al.faltantes_sede_nueva(mes(2026, 11, faltantes=[("A", 1, 10)]), [mes(2026, 10), posterior])
    assert a.negocio == "A"


# --- faltantes_fuera_de_rango --------------------------------------------------------------------
def test_fuera_de_rango_dispara():
    previos = [mes(2026, 8, faltantes=[("A", 1, 100)]), mes(2026, 9, faltantes=[("A", 1, 200)]),
               mes(2026, 10, faltantes=[("B", 1, 150)])]
    [a] = al.faltantes_fuera_de_rango(mes(2026, 11, faltantes=[("A", 5, 1000)]), previos)
    assert a.negocio is None
    assert a.mensaje == ("$1.000 en cobros que faltan en el Reporte BC, muy por encima de lo habitual "
                         "(promedio $150 en los 3 meses anteriores cargados).")


def test_fuera_de_rango_dentro_del_limite_no_dispara():
    previos = [mes(2026, 8, faltantes=[("A", 1, 100)]), mes(2026, 9, faltantes=[("A", 1, 200)]),
               mes(2026, 10, faltantes=[("B", 1, 150)])]
    assert al.faltantes_fuera_de_rango(mes(2026, 11, faltantes=[("A", 1, 200)]), previos) == []


def test_fuera_de_rango_sin_faltantes_previos_no_se_evalua():
    previos = [mes(2026, m) for m in (7, 8, 9, 10)]
    assert al.faltantes_fuera_de_rango(mes(2026, 11, faltantes=[("A", 13, 765800)]), previos) == []


def test_fuera_de_rango_con_menos_de_3_meses_no_se_evalua():
    previos = [mes(2026, 9, faltantes=[("A", 1, 10)]), mes(2026, 10)]
    assert al.faltantes_fuera_de_rango(mes(2026, 11, faltantes=[("A", 9, 9000)]), previos) == []


def test_fuera_de_rango_desvio_cero():
    previos = [mes(2026, m, faltantes=[("A", 1, 100)]) for m in (8, 9, 10)]
    assert al.faltantes_fuera_de_rango(mes(2026, 11, faltantes=[("A", 1, 100)]), previos) == []
    assert len(al.faltantes_fuera_de_rango(mes(2026, 11, faltantes=[("A", 1, 101)]), previos)) == 1


# --- comision_persistente ------------------------------------------------------------------------
def test_comision_dos_meses_seguidos_caso_noviembre():
    oct_ = mes(2026, 10, comision={"Chango": (29, 281100), "Uno": (1, 900)})
    nov = mes(2026, 11, comision={"Chango": (26, 256980), "Villanueva ": (4, 43540),
                                  "Platense": (2, 17670), "Pacheco": (1, 9900)})
    [a] = al.comision_persistente(nov, [oct_])           # Villanueva etc. no tuvieron exceso en oct acá
    assert a.negocio == "Chango"
    assert a.mensaje == ("2 meses seguidos con comisión de cadena mayor al precio (26 cobros y $256.980 "
                         "este mes). Concentra el 78 % del exceso del mes.")


def test_comision_racha_larga_y_corte_por_mes_sin_cargar():
    c = {"A": (1, 10)}
    previos = [mes(2026, 6, comision=c), mes(2026, 8, comision=c), mes(2026, 9, comision=c),
               mes(2026, 10, comision=c)]                 # julio no está cargado: corta la racha
    [a] = al.comision_persistente(mes(2026, 11, comision=c), previos)
    assert a.datos["meses_seguidos"] == 4


def test_comision_racha_cruza_el_anio():
    c = {"A": (1, 10)}
    [a] = al.comision_persistente(mes(2027, 1, comision=c), [mes(2026, 12, comision=c)])
    assert a.datos["meses_seguidos"] == 2


def test_comision_un_solo_mes_no_dispara():
    assert al.comision_persistente(mes(2026, 11, comision={"A": (1, 10)}), [mes(2026, 10)]) == []
    assert al.comision_persistente(mes(2026, 11, comision={"A": (1, 10)}), []) == []


def test_comision_nombre_con_espacios_se_muestra_recortado():
    c = {"SportClub Villanueva ": (4, 43540)}
    [a] = al.comision_persistente(mes(2026, 11, comision=c), [mes(2026, 10, comision=c)])
    assert a.negocio == "SportClub Villanueva"
    assert "1 cobro" not in a.mensaje and "4 cobros" in a.mensaje and "100 %" in a.mensaje


# --- volumen_atipico -----------------------------------------------------------------------------
def test_volumen_por_encima():
    previos = [mes(2026, m, cobros=1000) for m in range(5, 11)]
    [a] = al.volumen_atipico(mes(2026, 11, cobros=1100), previos)       # exactamente +10 %: dispara
    assert a.mensaje == "1.100 en noviembre, 10 % por encima del promedio de los últimos 6 meses (1.000)."


def test_volumen_por_debajo_con_3_meses():
    previos = [mes(2026, m, cobros=14000) for m in (8, 9, 10)]
    [a] = al.volumen_atipico(mes(2026, 11, cobros=12000), previos)
    assert a.mensaje == ("12.000 en noviembre, 14 % por debajo del promedio de los 3 meses anteriores "
                         "cargados (14.000).")


def test_volumen_normal_o_poca_historia_no_dispara():
    previos = [mes(2026, m, cobros=1000) for m in range(5, 11)]
    assert al.volumen_atipico(mes(2026, 11, cobros=1099), previos) == []
    assert al.volumen_atipico(mes(2026, 11, cobros=5000), previos[-2:]) == []


def test_volumen_usa_solo_6_meses():
    previos = [mes(2026, 1, cobros=100_000)] + [mes(2026, m, cobros=1000) for m in range(5, 11)]
    assert al.volumen_atipico(mes(2026, 11, cobros=1000), previos) == []


# --- conjunto ------------------------------------------------------------------------------------
def test_generar_alertas_orden_fijo_y_mes_sin_historia():
    previos = [mes(2026, m, cobros=1000, faltantes=[("A", 1, 10)], comision={"X": (1, 5)}) for m in (8, 9, 10)]
    actual = mes(2026, 11, cobros=2000, faltantes=[("A", 1, 10), ("B", 3, 5000)], comision={"X": (2, 7)})
    assert reglas(generar_alertas(actual, previos)) == [
        al.FALTANTES_SEDE_NUEVA, al.FALTANTES_FUERA_DE_RANGO, al.COMISION_PERSISTENTE, al.VOLUMEN_ATIPICO]
    assert generar_alertas(actual, []) == []


@pytest.mark.parametrize("n, esperado", [(0, "0"), (999, "999"), (14461, "14.461"), (1028597454.7, "1.028.597.455")])
def test_formato_es_ar(n, esperado):
    assert al._num(n) == esperado
