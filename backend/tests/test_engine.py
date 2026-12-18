"""Tests del motor con datos sintéticos (sin datos personales)."""
import pandas as pd
import pytest

from app.conciliacion import engine as e


def fila(boleta, precio=100.0, monto=95.0, cadena=0.0, procesador="MercadoPago", negocio="Sede A"):
    return {
        e.COL_DNI: "1", e.COL_BOLETA: boleta, e.COL_ID_PAGO: f"p-{boleta}", e.COL_PROCESADOR: procesador,
        e.COL_PERIODO: "11/2026", e.COL_PRECIO_FINAL: precio, e.COL_COMISION_MP: 2.0,
        e.COL_IMPUESTOS_MP: 3.0, e.COL_COMISION_CADENA: cadena, e.COL_MONTO_RECIBIDO: monto,
        e.COL_FECHA_APROBACION: "01/11/2026", e.COL_NEGOCIO: negocio,
    }


def test_estados_mp_contra_bc():
    mp = pd.DataFrame([fila("a"), fila("b", monto=90.0), fila("c")])
    bc = pd.DataFrame([fila("a"), fila("b", monto=95.0)])
    r = e.conciliar(mp, bc)
    assert r.conteo_estados_mp == {e.OK: 1, e.DIFERENCIA: 1, e.FALTA_EN_BC: 1}


def test_tolerancia():
    mp = pd.DataFrame([fila("a", monto=95.005)])
    bc = pd.DataFrame([fila("a", monto=95.0)])
    assert e.conciliar(mp, bc).conteo_estados_mp[e.OK] == 1
    assert e.conciliar(mp, bc, tolerancia=0.001).conteo_estados_mp[e.DIFERENCIA] == 1


def test_falta_en_mp_solo_considera_mp_con_cadena_cero():
    mp = pd.DataFrame([fila("a")])
    bc = pd.DataFrame([
        fila("a"),
        fila("x"),                                   # MP, cadena 0, no está en MP -> falta
        fila("y", cadena=500.0),                     # MP con comisión: no aplica
        fila("z", procesador="Efectivo"),            # efectivo: no aplica
    ])
    r = e.conciliar(mp, bc)
    assert r.faltan_en_mp == 1
    assert r.totales_bc_mp_cadena0.cantidad == 2


def test_alerta_comision_mayor_al_precio():
    mp = pd.DataFrame([fila("a")])
    bc = pd.DataFrame([
        fila("a"),
        fila("k", precio=15.0, cadena=8850.0),
        fila("m", precio=10000.0, cadena=10900.0),
        fila("n", precio=52500.0, cadena=10900.0),   # comisión menor al precio: sin alerta
        fila("q", precio=10.0, cadena=900.0, procesador="Efectivo"),
    ])
    r = e.conciliar(mp, bc)
    assert r.alertas_comision == 2
    assert r.exceso_comision == pytest.approx((8850 - 15) + (10900 - 10000))


def test_excepciones_sin_datos_de_contacto():
    mp = pd.DataFrame([fila("c")])
    mp["Email del Socio"] = "x@y.com"
    r = e.conciliar(mp, pd.DataFrame([fila("a")]))
    assert all("Email del Socio" not in x for x in r.excepciones)
