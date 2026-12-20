"""Cruce MP vs ARCA con datos inventados (sin facturas reales todavía)."""
import io
import os
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.conciliacion import arca as a, engine as e
from tests.test_engine import fila

NOV = date(2026, 11, 1)
# Encabezados del export real (incluye columnas que no se usan)
ENCABEZADOS = ["Fecha", "Tipo", "Punto de Venta", "Número Desde", "Número Hasta", "Cód. Autorización",
               "Tipo Doc. Receptor", "Nro. Doc. Receptor", "Denominación Receptor", "Tipo Cambio", "Moneda", "Imp. Total"]


def cobro(boleta, dni="30111222", precio=100.0, dia="05/11/2026", procesador="MercadoPago", cadena=0.0, sede="Sede A"):
    return {**fila(boleta, precio=precio, procesador=procesador, cadena=cadena),
            e.COL_DNI: dni, e.COL_FECHA_APROBACION: dia, e.COL_NEGOCIO_VENDEDOR: sede}


def factura(numero, dni="30111222", total=100.0, dia="06/11/2026", tipo="6 - Factura B", hasta=None, moneda="$"):
    return [dia, tipo, "1", str(numero), str(hasta or numero), f"cae{numero}", "96" if dni else "99", dni or "0",
            "NOMBRE DEL SOCIO", "1", moneda, total]


CIERRE = factura(999, "99999999", 1.0, "05/12/2026")     # el archivo cubre hasta el 5/12


def xlsx_arca(facturas) -> bytes:
    buf = io.BytesIO()
    titulo = ["Mis Comprobantes Emitidos - CUIT 30000000007"] + [None] * (len(ENCABEZADOS) - 1)
    filas = [titulo, ENCABEZADOS, *facturas]
    pd.DataFrame(filas).to_excel(buf, index=False, header=False)
    return buf.getvalue()


def conciliar(mp, facturas, bc=(), cierre=True):
    arca = a.leer_arca(io.BytesIO(xlsx_arca([*facturas, *([CIERRE] if cierre else [])])))
    return a.conciliar_arca(pd.DataFrame(mp), pd.DataFrame([*mp, *bc]), arca, NOV)


def conteo(r):
    return {k: v["cantidad"] for k, v in r.estados.items() if v["cantidad"]}


@pytest.mark.parametrize("dia,estado", [
    ("05/11/2026", a.CON_FACTURA), ("08/11/2026", a.CON_FACTURA),
    ("09/11/2026", a.DEMORA), ("05/12/2026", a.DEMORA),
])
def test_plazo_de_la_factura(dia, estado):
    assert conteo(conciliar([cobro("x")], [factura(1, dia=dia), factura(2, "1", 7.0)])) == {estado: 1, a.SIN_EXPLICAR: 1}


def test_factura_anterior_al_cobro_no_sirve():
    r = conciliar([cobro("x")], [factura(1, dia="04/11/2026")])
    assert conteo(r) == {a.SIN_FACTURA: 1, a.SIN_EXPLICAR: 1}


def test_documento_cuit_y_ceros():
    r = conciliar([cobro("x", "30111222"), cobro("y", "05222333")],
                  [factura(1, "20-30111222-7"), factura(2, "5222333")])
    assert conteo(r) == {a.CON_FACTURA: 2}


def test_dos_cobros_iguales_necesitan_dos_facturas():
    r = conciliar([cobro("x"), cobro("y")], [factura(1)])
    assert conteo(r) == {a.CON_FACTURA: 1, a.SIN_FACTURA: 1}


def test_gana_la_fecha_mas_cercana():
    mp = [cobro("lejos", dia="04/11/2026"), cobro("cerca", dia="06/11/2026")]
    r = conciliar(mp, [factura(1, dia="06/11/2026")])
    assert [d["id_boleta"] for d in r.detalle if d["estado"] == a.SIN_FACTURA] == ["lejos"]


def test_facturas_que_explica_el_reporte_bc():
    bc = [cobro("ef", "1", procesador="Efectivo"), cobro("cadena", "2", cadena=50.0)]
    r = conciliar([cobro("x")], [factura(1), factura(2, "1"), factura(3, "2"), factura(4, "3")], bc)
    assert conteo(r) == {a.CON_FACTURA: 1, a.EFECTIVO: 1, a.OTRO_MP: 1, a.SIN_EXPLICAR: 1}
    ef = next(d for d in r.detalle if d["estado"] == a.EFECTIVO)
    assert (ef["id_boleta"], ef["factura"]) == ("ef", "6 - Factura B 1-2")


def test_efectivo_en_termino_le_gana_a_mp_con_demora():
    r = conciliar([cobro("x", dia="01/11/2026")], [factura(1, dia="10/11/2026")],
                  [cobro("ef", dia="09/11/2026", procesador="Efectivo")])
    assert conteo(r) == {a.SIN_FACTURA: 1, a.EFECTIVO: 1}


def test_diferencia_y_sin_documento():
    r = conciliar([cobro("x"), cobro("y", "2", 200.0)], [factura(1, total=90.0), factura(2, None, 200.0)])
    assert conteo(r) == {a.DIFERENCIA: 1, a.POR_IMPORTE: 1}
    dif = next(d for d in r.detalle if d["estado"] == a.DIFERENCIA)
    assert (dif["importe_cobro"], dif["importe_factura"]) == (100, 90)
    # Una factura CON documento de otro socio nunca se empareja solo por importe
    assert conteo(conciliar([cobro("x")], [factura(1, "9")])) == {a.SIN_FACTURA: 1, a.SIN_EXPLICAR: 1}


def test_nota_de_credito_anula_la_factura():
    for tipo in ("8 - Nota de Crédito B", "8"):
        r = conciliar([cobro("x")], [factura(1), factura(2, tipo=tipo, dia="07/11/2026")])
        assert conteo(r) == {a.SIN_FACTURA: 1, a.NOTA_CREDITO: 1, a.ANULADA: 1}


def test_comprobantes_a_revisar():
    r = conciliar([cobro("x")], [factura(1), factura(2, "1", hasta=9), factura(3, "1", moneda="USD"),
                                 factura(4, "1", tipo="7 - Nota de Débito B")])
    assert conteo(r) == {a.CON_FACTURA: 1, a.REVISAR: 3}


def test_bordes_del_mes():
    mp = [cobro("fin", "1", dia="30/11/2026"), cobro("x")]
    facturas = [factura(1), factura(2, "8", dia="02/11/2026"), factura(3, "9", dia="31/10/2026")]
    # El archivo llega al 5/12: la factura de diciembre cuenta para el cobro del 30/11 y las demás se ignoran
    r = conciliar(mp, [*facturas, factura(4, "1", dia="01/12/2026"), factura(5, "7", dia="03/12/2026")])
    assert conteo(r) == {a.CON_FACTURA: 2, a.MES_ANTERIOR: 1}
    # El archivo termina el 30/11: todavía no se puede decir que falte
    r = conciliar(mp, [*facturas, factura(6, "7", dia="30/11/2026")], cierre=False)
    assert conteo(r) == {a.CON_FACTURA: 1, a.PENDIENTE: 1, a.MES_ANTERIOR: 1, a.SIN_EXPLICAR: 1}


def test_totales_y_sedes():
    mp = [cobro("a", "1"), cobro("b", "2", 52500.1, sede="Sede B"), cobro("c", "3", 50.0, sede="Sede B"),
          cobro("gratis", "4", 0.0)]
    r = conciliar(mp, [factura(1, "1"), factura(2, "3", "50,00")])
    assert (r.cobros_cantidad, r.cobros_monto) == (3, 52650.1)          # el de precio 0 no se factura
    assert sum(r.estados[s]["cantidad"] for s in a.ESTADOS_COBRO) == 3
    assert r.sin_factura_por_sede == [{"sede": "Sede B", "cantidad": 1, "monto": 52500.1, "cobros": 2}]
    assert (r.periodo, r.facturas_hasta) == ("2026-11", "2026-12-05")
    assert "NOMBRE" not in str(r.to_dict())                             # el nombre del socio no sale nunca


@pytest.mark.parametrize("contenido,mensaje", [
    (xlsx_arca([]), "ninguna factura"),
    (xlsx_arca([factura(1, dia="05/10/2026")]), "11/2026"),
    (xlsx_arca([factura(1, total="mucho")]), "no se entiende"),
    (xlsx_arca([factura(1, dia="ayer")]), "no se entiende"),
])
def test_archivo_invalido(contenido, mensaje):
    with pytest.raises(e.ReporteInvalido, match=mensaje):
        a.conciliar_arca(pd.DataFrame([cobro("x")]), pd.DataFrame([cobro("x")]), a.leer_arca(io.BytesIO(contenido)), NOV)


def test_export_vacio_real():
    """El único export real que hay: confirma que se reconocen sus encabezados."""
    archivos = list(Path(os.environ.get("CONCILIADOR_DATOS", "no-existe")).glob("Mis Comprobantes Emitidos*.xlsx"))
    if not archivos:
        pytest.skip("Sin export de ARCA en CONCILIADOR_DATOS")
    with pytest.raises(e.ReporteInvalido, match="ninguna factura"):
        a.leer_arca(archivos[0])
