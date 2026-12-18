"""Motor de conciliación: PROCESADOR MP (comisión cadena 0) vs REPORTE BC (sistema Sport Club).

Funciones puras sobre pandas, sin base de datos ni HTTP, para poder testearlas solas.
La lógica replica la plantilla Excel validada con octubre y noviembre 2026
(ver docs/logica-conciliacion.md).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import BinaryIO

import pandas as pd

# --- Columnas usadas (por nombre, no por letra) -----------------------------
COL_DNI = "DNI del Socio"
COL_BOLETA = "Id de la Boleta"          # clave del cruce (única en ambos reportes)
COL_ID_PAGO = "ID del pago"
COL_PROCESADOR = "Procesador"
COL_PERIODO = "Periodo"
COL_PRECIO_FINAL = "Precio Final"
COL_COMISION_MP = "Comision mp"
COL_IMPUESTOS_MP = "Impuestos mp"
COL_COMISION_CADENA = "Comisión de cadena"
COL_MONTO_RECIBIDO = "Monto recibido"
COL_FECHA_ORIGINAL = "Fecha Original del Pago"
COL_FECHA_APROBACION = "Fecha de Aprobación"
COL_FECHA_ACREDITACION = "Fecha de Acreditación"
COL_PLAN = "Nombre del Plan"
COL_NEGOCIO = "Negocio"
COL_NEGOCIO_VENDEDOR = "Negocio vendedor"

COLUMNAS_REQUERIDAS = [
    COL_DNI, COL_BOLETA, COL_ID_PAGO, COL_PROCESADOR, COL_PERIODO,
    COL_PRECIO_FINAL, COL_COMISION_MP, COL_IMPUESTOS_MP, COL_COMISION_CADENA,
    COL_MONTO_RECIBIDO, COL_FECHA_APROBACION, COL_NEGOCIO,
]
COLUMNAS_IMPORTE = [COL_PRECIO_FINAL, COL_COMISION_MP, COL_IMPUESTOS_MP,
                    COL_COMISION_CADENA, COL_MONTO_RECIBIDO]
# Importes que se comparan entre MP y BC para el mismo cobro
COLUMNAS_COMPARADAS = [COL_PRECIO_FINAL, COL_MONTO_RECIBIDO, COL_COMISION_CADENA]

PROCESADOR_MP = "MercadoPago"
TOLERANCIA_DEFAULT = 0.01

# Estados de un cobro del archivo MP
OK = "OK"
DIFERENCIA = "Diferencia de importe"
FALTA_EN_BC = "Falta en BC"
# Estado de un cobro del Reporte BC (MP, comisión cadena 0) que no está en MP
FALTA_EN_MP = "Falta en archivo MP"
# Alerta sobre cobros MP del Reporte BC
ALERTA_COMISION = "Comisión cadena > Precio final"

# Columnas que se guardan de cada excepción. Sin email ni teléfono (minimizar datos personales).
COLUMNAS_EXCEPCION = [COL_BOLETA, COL_ID_PAGO, COL_DNI, COL_PERIODO, COL_NEGOCIO,
                      COL_NEGOCIO_VENDEDOR, COL_PLAN, COL_FECHA_ORIGINAL,
                      COL_FECHA_APROBACION, COL_FECHA_ACREDITACION,
                      COL_PRECIO_FINAL, COL_MONTO_RECIBIDO, COL_COMISION_CADENA]

COLUMNAS_LEIDAS = set(COLUMNAS_REQUERIDAS) | set(COLUMNAS_EXCEPCION)


class ReporteInvalido(ValueError):
    """El archivo no tiene el formato esperado."""


def _motor_excel() -> str:
    """calamine lee el Reporte BC (~24 MB) en ~7 s contra ~31 s de openpyxl, con los mismos valores."""
    try:
        import python_calamine  # noqa: F401
        return "calamine"
    except ImportError:
        return "openpyxl"


MOTOR_EXCEL = _motor_excel()


# --- Lectura ----------------------------------------------------------------
def leer_reporte(origen: str | Path | BinaryIO, nombre: str = "reporte") -> pd.DataFrame:
    """Lee un .xlsx de MP o BC. Detecta la fila de encabezados (normalmente la 3)."""
    crudo = pd.read_excel(origen, header=None, nrows=15, dtype=object, engine=MOTOR_EXCEL)
    fila_header = None
    for i, fila in crudo.iterrows():
        if any(str(v).strip() == COL_DNI for v in fila.values):
            fila_header = i
            break
    if fila_header is None:
        raise ReporteInvalido(f"{nombre}: no se encontró la fila de encabezados ('{COL_DNI}').")

    if hasattr(origen, "seek"):
        origen.seek(0)
    df = pd.read_excel(
        origen, header=fila_header, engine=MOTOR_EXCEL,
        dtype={COL_DNI: str, COL_BOLETA: str, COL_ID_PAGO: str},
        # Solo las columnas que se usan: baja la memoria y deja afuera email y teléfono.
        usecols=lambda c: str(c).strip() in COLUMNAS_LEIDAS,
    )
    df.columns = [str(c).strip() for c in df.columns]

    faltantes = [c for c in COLUMNAS_REQUERIDAS if c not in df.columns]
    if faltantes:
        raise ReporteInvalido(f"{nombre}: faltan columnas {faltantes}.")

    df = df[df[COL_BOLETA].notna() & (df[COL_BOLETA].astype(str).str.strip() != "")].copy()
    df[COL_BOLETA] = df[COL_BOLETA].astype(str).str.strip()
    for c in COLUMNAS_IMPORTE:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)

    duplicadas = df[COL_BOLETA].duplicated().sum()
    if duplicadas:
        raise ReporteInvalido(f"{nombre}: {duplicadas} boletas repetidas; el cruce necesita '{COL_BOLETA}' única.")
    return df.reset_index(drop=True)


# --- Resultado --------------------------------------------------------------
@dataclass
class Totales:
    cantidad: int
    precio_final: float
    comision_mp: float
    impuestos_mp: float
    comision_cadena: float
    monto_recibido: float


@dataclass
class ResultadoConciliacion:
    tolerancia: float
    totales_mp: Totales
    totales_bc_mp_cadena0: Totales
    conteo_estados_mp: dict[str, int]
    faltan_en_mp: int
    alertas_comision: int
    exceso_comision: float              # suma de (comisión cadena - precio final) en alertas
    periodo: str | None = None          # "AAAA-MM" más frecuente en Fecha de Aprobación del archivo MP
    por_negocio: list[dict] = field(default_factory=list)
    excepciones: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _totales(df: pd.DataFrame) -> Totales:
    return Totales(
        cantidad=int(len(df)),
        precio_final=round(float(df[COL_PRECIO_FINAL].sum()), 2),
        comision_mp=round(float(df[COL_COMISION_MP].sum()), 2),
        impuestos_mp=round(float(df[COL_IMPUESTOS_MP].sum()), 2),
        comision_cadena=round(float(df[COL_COMISION_CADENA].sum()), 2),
        monto_recibido=round(float(df[COL_MONTO_RECIBIDO].sum()), 2),
    )


def _registros(df: pd.DataFrame, tipo: str, extra: list[str] | None = None) -> list[dict]:
    cols = [c for c in COLUMNAS_EXCEPCION if c in df.columns] + (extra or [])
    out = df[cols].copy()
    out.insert(0, "tipo", tipo)
    out = out.astype(object).where(out.notna(), None)
    return out.to_dict(orient="records")


# --- Conciliación -----------------------------------------------------------
def detectar_periodo(df: pd.DataFrame) -> str | None:
    """Mes del reporte ("AAAA-MM") según la Fecha de Aprobación más frecuente (formato dd/mm/aaaa)."""
    fechas = pd.to_datetime(df[COL_FECHA_APROBACION].astype(str), format="%d/%m/%Y", errors="coerce").dropna()
    if fechas.empty:
        return None
    return fechas.dt.strftime("%Y-%m").mode().iloc[0]


def conciliar(mp: pd.DataFrame, bc: pd.DataFrame, tolerancia: float = TOLERANCIA_DEFAULT) -> ResultadoConciliacion:
    """Cruza MP contra BC por Id de la Boleta.

    - MP → BC: cada cobro del archivo MP se busca en BC y se comparan Precio Final,
      Monto recibido y Comisión de cadena. Estado: OK / Diferencia de importe / Falta en BC.
    - BC → MP: los cobros de BC con Procesador = MercadoPago y Comisión de cadena = 0
      deben estar en el archivo MP. Si no: Falta en archivo MP.
    - Alerta: cobros de BC con Procesador = MercadoPago y Comisión de cadena > Precio Final.
    """
    bc_cols = [COL_BOLETA] + COLUMNAS_COMPARADAS
    cruce = mp.merge(bc[bc_cols], on=COL_BOLETA, how="left", suffixes=("", "_bc"), indicator=True)
    en_bc = cruce["_merge"] == "both"

    hay_dif = pd.Series(False, index=cruce.index)
    for c in COLUMNAS_COMPARADAS:
        cruce[f"dif_{c}"] = (cruce[c] - cruce[f"{c}_bc"]).where(en_bc)
        hay_dif |= en_bc & ((cruce[f"dif_{c}"]).abs() > tolerancia)

    cruce["estado"] = FALTA_EN_BC
    cruce.loc[en_bc & ~hay_dif, "estado"] = OK
    cruce.loc[en_bc & hay_dif, "estado"] = DIFERENCIA

    es_mp = bc[COL_PROCESADOR] == PROCESADOR_MP
    bc_cadena0 = bc[es_mp & (bc[COL_COMISION_CADENA] == 0)]
    faltan_mp = bc_cadena0[~bc_cadena0[COL_BOLETA].isin(mp[COL_BOLETA])]

    alertas = bc[es_mp & (bc[COL_COMISION_CADENA] > bc[COL_PRECIO_FINAL])].copy()
    alertas["exceso_comision"] = alertas[COL_COMISION_CADENA] - alertas[COL_PRECIO_FINAL]

    conteo = {e: int((cruce["estado"] == e).sum()) for e in (OK, DIFERENCIA, FALTA_EN_BC)}

    excepciones = (
        _registros(cruce[cruce["estado"] == FALTA_EN_BC], FALTA_EN_BC)
        + _registros(cruce[cruce["estado"] == DIFERENCIA], DIFERENCIA,
                     [f"dif_{c}" for c in COLUMNAS_COMPARADAS])
        + _registros(faltan_mp, FALTA_EN_MP)
        + _registros(alertas, ALERTA_COMISION, ["exceso_comision"])
    )

    return ResultadoConciliacion(
        tolerancia=tolerancia,
        totales_mp=_totales(mp),
        totales_bc_mp_cadena0=_totales(bc_cadena0),
        conteo_estados_mp=conteo,
        faltan_en_mp=int(len(faltan_mp)),
        alertas_comision=int(len(alertas)),
        exceso_comision=round(float(alertas["exceso_comision"].sum()), 2),
        periodo=detectar_periodo(mp),
        por_negocio=_resumen_por_negocio(cruce, faltan_mp, alertas),
        excepciones=excepciones,
    )


def _resumen_por_negocio(cruce: pd.DataFrame, faltan_mp: pd.DataFrame, alertas: pd.DataFrame) -> list[dict]:
    def agg(df, prefijo, col_monto):
        if df.empty:
            return pd.DataFrame(columns=[f"{prefijo}_cantidad", f"{prefijo}_monto"])
        g = df.groupby(COL_NEGOCIO)[col_monto].agg(["count", "sum"])
        g.columns = [f"{prefijo}_cantidad", f"{prefijo}_monto"]
        return g

    partes = [
        agg(cruce, "cobros_mp", COL_MONTO_RECIBIDO),
        agg(cruce[cruce["estado"] == FALTA_EN_BC], "falta_en_bc", COL_MONTO_RECIBIDO),
        agg(cruce[cruce["estado"] == DIFERENCIA], "diferencia", COL_MONTO_RECIBIDO),
        agg(faltan_mp, "falta_en_mp", COL_MONTO_RECIBIDO),
        agg(alertas, "alerta_comision", "exceso_comision"),
    ]
    tabla = pd.concat(partes, axis=1).astype(float).fillna(0)
    for c in tabla.columns:
        tabla[c] = tabla[c].astype(int) if c.endswith("_cantidad") else tabla[c].round(2)
    tabla = tabla.reset_index().rename(columns={"index": "negocio", COL_NEGOCIO: "negocio"})
    return tabla.to_dict(orient="records")


def conciliar_archivos(archivo_mp, archivo_bc, tolerancia: float = TOLERANCIA_DEFAULT) -> ResultadoConciliacion:
    mp = leer_reporte(archivo_mp, "PROCESADOR MP")
    bc = leer_reporte(archivo_bc, "REPORTE BC")
    return conciliar(mp, bc, tolerancia)
