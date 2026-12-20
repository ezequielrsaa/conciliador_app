"""Cruce de los cobros de Mercado Pago contra las facturas de ARCA ("Mis Comprobantes Emitidos").

Funciones puras. No hay un ID común: se empareja por DNI + importe + fecha (ver docs/conciliacion-arca.md).
Las facturas que no son del archivo MP se buscan en el Reporte BC, que trae los cobros en efectivo.
Reglas todavía sin validar con facturas reales.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import BinaryIO

import pandas as pd

from . import engine as e
from .sedes import sede_de

COL_FECHA = "Fecha"
COL_TIPO = "Tipo"
COL_PUNTO_VENTA = "Punto de Venta"
COL_NUMERO = "Número Desde"
COL_NUMERO_HASTA = "Número Hasta"
COL_CAE = "Cód. Autorización"
COL_DOCUMENTO = "Nro. Doc. Receptor"
COL_MONEDA = "Moneda"
COL_IMPORTE = "Imp. Total"
# 'Denominación Receptor' (nombre del socio) no se lee a propósito.
COLUMNAS_ARCA = [COL_FECHA, COL_TIPO, COL_PUNTO_VENTA, COL_NUMERO, COL_NUMERO_HASTA, COL_CAE,
                 COL_DOCUMENTO, COL_MONEDA, COL_IMPORTE]

MONEDA_PESOS = {"$", "PES", "ARS"}
NOTAS_CREDITO = {3, 8, 13, 53, 110, 112, 113, 114, 203, 208, 213}    # códigos de comprobante de ARCA
NOTAS_DEBITO = {2, 7, 12, 52, 115, 116, 117, 202, 207, 212}

DIAS_FACTURA = 3       # la factura sale a las 24 h del pago; hasta 3 días es normal
DIAS_DEMORA = 30       # máximo para reconocer una factura tardía

CON_FACTURA = "Con factura"
DEMORA = "Facturado con demora"
POR_IMPORTE = "Emparejado por importe"
DIFERENCIA = "Diferencia de importe"
SIN_FACTURA = "Cobro sin factura"
PENDIENTE = "Pendiente de factura"
EFECTIVO = "Factura en efectivo"
OTRO_MP = "Factura de otro cobro de MP"
SIN_EXPLICAR = "Factura sin explicar"
MES_ANTERIOR = "Factura de posible mes anterior"
REVISAR = "Comprobante a revisar"
NOTA_CREDITO = "Nota de crédito"
ANULADA = "Factura anulada"

# Estados en los que la fila es un cobro del archivo MP (cada cobro cae en uno solo)
ESTADOS_COBRO = [CON_FACTURA, DEMORA, POR_IMPORTE, DIFERENCIA, SIN_FACTURA, PENDIENTE]
ESTADOS = ESTADOS_COBRO + [EFECTIVO, OTRO_MP, SIN_EXPLICAR, MES_ANTERIOR, REVISAR, NOTA_CREDITO, ANULADA]
# Normales y muy numerosos: solo se informan los totales
SIN_DETALLE = {CON_FACTURA, OTRO_MP}


@dataclass
class ResultadoArca:
    periodo: str                       # "AAAA-MM"
    facturas_desde: str                # primera y última fecha de los comprobantes del archivo
    facturas_hasta: str
    cobros_cantidad: int
    cobros_monto: float
    estados: dict[str, dict]           # estado -> {cantidad, monto}
    sin_factura_por_sede: list[dict]   # sede, cantidad, monto, cobros (total de cobros de la sede)
    detalle: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


# --- Lectura ----------------------------------------------------------------
def _documento(v) -> str | None:
    """DNI sin ceros adelante. De un CUIT/CUIL (11 dígitos) toma el DNI que contiene. Vacío o 0 → None."""
    digitos = re.sub(r"\D", "", re.sub(r"\.0$", "", str(v))) if pd.notna(v) else ""
    if len(digitos) == 11:
        digitos = digitos[2:10]
    return digitos.lstrip("0") or None


def _centavos(v) -> int | None:
    """Importe en centavos: 52500, "52500.5" o "52.500,50". None si no es un número."""
    texto = str(v).strip().lstrip("$").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return round(float(texto) * 100)
    except (ValueError, OverflowError):
        return None


def _fechas(s: pd.Series) -> pd.Series:
    texto = s.astype(str).str.strip()
    f = pd.to_datetime(texto, format="%d/%m/%Y", errors="coerce")
    return f.fillna(pd.to_datetime(texto.str.slice(0, 10), format="%Y-%m-%d", errors="coerce"))


def _clase(tipo) -> str:
    """"6 - Factura B" o "6" → factura; las notas de crédito y débito se tratan aparte."""
    texto = str(tipo).lower()
    codigo = re.match(r"\s*(\d+)", texto)
    n = int(codigo.group(1)) if codigo else None
    if "crédito" in texto or "credito" in texto or n in NOTAS_CREDITO:
        return "credito"
    if "débito" in texto or "debito" in texto or n in NOTAS_DEBITO:
        return "debito"
    return "factura"


def leer_arca(origen: str | Path | BinaryIO) -> pd.DataFrame:
    """Lee el .xlsx de Mis Comprobantes Emitidos. Devuelve una fila por comprobante, ya normalizada."""
    nombre = "Mis Comprobantes"
    try:
        crudo = pd.read_excel(origen, header=None, dtype=str, engine=e.MOTOR_EXCEL)
    except Exception as ex:     # cada motor de Excel tira su propio error si el archivo no es un .xlsx
        raise e.ReporteInvalido(f"{nombre}: no se pudo leer como Excel (.xlsx).") from ex
    fila = next((i for i in range(min(15, len(crudo)))
                 if COL_CAE in [str(v).strip() for v in crudo.iloc[i]]), None)
    if fila is None:
        raise e.ReporteInvalido(f"{nombre}: no se encontró la fila de encabezados ('{COL_CAE}').")
    df = crudo.iloc[fila + 1:].copy()
    df.columns = [str(c).strip() for c in crudo.iloc[fila]]
    faltan = [c for c in COLUMNAS_ARCA if c not in df.columns]
    if faltan:
        raise e.ReporteInvalido(f"{nombre}: faltan columnas {faltan}.")
    df = df[COLUMNAS_ARCA]
    df = df[df[COL_CAE].notna() | df[COL_IMPORTE].notna()]
    if df.empty:
        raise e.ReporteInvalido(f"{nombre}: el archivo no tiene ninguna factura.")

    sal = pd.DataFrame({
        "fecha": _fechas(df[COL_FECHA]),
        "dni": df[COL_DOCUMENTO].map(_documento),
        "centavos": df[COL_IMPORTE].map(_centavos),
        "clase": df[COL_TIPO].map(_clase),
        "factura": (df[COL_TIPO].fillna("") + " " + df[COL_PUNTO_VENTA].fillna("") + "-"
                    + df[COL_NUMERO].fillna("")).str.strip(),
        "cae": df[COL_CAE],
        "a_mano": (df[COL_NUMERO_HASTA].notna() & (df[COL_NUMERO_HASTA] != df[COL_NUMERO]))
                  | ~df[COL_MONEDA].fillna("$").str.strip().str.upper().isin(MONEDA_PESOS),
    }).reset_index(drop=True)
    # Es plata: si algo no se entiende se avisa, no se toma como 0.
    ilegibles = int((sal["fecha"].isna() | sal["centavos"].isna()).sum())
    if ilegibles:
        raise e.ReporteInvalido(f"{nombre}: {ilegibles} comprobantes tienen una fecha o un importe que no se entiende.")
    sal["centavos"] = sal["centavos"].astype("int64").abs()     # las notas de crédito pueden venir en negativo
    return sal


# --- Cruce ------------------------------------------------------------------
def _cobros(df: pd.DataFrame) -> pd.DataFrame:
    """Cobros de un reporte MP o BC, normalizados. Sin los de precio 0, que no se facturan."""
    df = df[df[e.COL_PRECIO_FINAL] > 0]

    def col(c):
        return df[c] if c in df.columns else pd.Series(None, index=df.index, dtype=object)

    return pd.DataFrame({
        "fecha": _fechas(df[e.COL_FECHA_APROBACION]),
        "dni": df[e.COL_DNI].map(_documento),
        "centavos": (df[e.COL_PRECIO_FINAL] * 100).round().astype("int64"),
        "sede": [sede_de(v, n) for v, n in zip(col(e.COL_NEGOCIO_VENDEDOR), df[e.COL_NEGOCIO])],
        "id_boleta": df[e.COL_BOLETA],
        "id_pago": df[e.COL_ID_PAGO],
    }).reset_index(drop=True)


def _emparejar(antes: pd.DataFrame, despues: pd.DataFrame, claves: list[str], desde: int, hasta: int) -> dict[int, int]:
    """Pares {índice de `antes`: índice de `despues`} uno a uno, con las mismas `claves` y `despues`
    entre `desde` y `hasta` días posterior. Empieza por la menor distancia: gana la fecha más cercana.
    """
    antes, despues = antes.dropna(subset=["fecha", *claves]), despues.dropna(subset=["fecha", *claves])
    antes = antes[antes[claves[0]].isin(despues[claves[0]])]     # el BC trae 100 mil cobros de otros socios
    pares: dict[int, int] = {}
    for dias in range(desde, hasta + 1):
        a = antes[[*claves, "fecha"]].assign(fecha=antes["fecha"] + pd.Timedelta(days=dias), a=antes.index)
        d = despues[[*claves, "fecha"]].assign(d=despues.index)
        # n: con varios iguales el mismo día, el primero va con el primero, el segundo con el segundo...
        a["n"] = a.groupby([*claves, "fecha"]).cumcount()
        d["n"] = d.groupby([*claves, "fecha"]).cumcount()
        nuevos = a.merge(d, on=[*claves, "fecha", "n"])
        pares.update(zip(nuevos["a"].tolist(), nuevos["d"].tolist()))
        antes, despues = antes.drop(nuevos["a"]), despues.drop(nuevos["d"])
        if antes.empty or despues.empty:
            break
    return pares


def conciliar_arca(mp: pd.DataFrame, bc: pd.DataFrame, arca: pd.DataFrame, periodo: date) -> ResultadoArca:
    """Cruza los cobros del archivo MP y el Reporte BC (leer_reporte) contra las facturas (leer_arca)."""
    inicio = pd.Timestamp(periodo)
    fin = inicio + pd.offsets.MonthEnd(0)
    if not arca["fecha"].between(inicio, fin).any():
        raise e.ReporteInvalido(f"Mis Comprobantes: no hay facturas de {periodo:%m/%Y}, el mes elegido.")
    ultima = arca["fecha"].max()

    cobros = _cobros(mp)
    bc = bc[~bc[e.COL_BOLETA].isin(mp[e.COL_BOLETA])]
    otros = {EFECTIVO: _cobros(bc[bc[e.COL_PROCESADOR] == "Efectivo"]),
             OTRO_MP: _cobros(bc[bc[e.COL_PROCESADOR] == e.PROCESADOR_MP])}
    facturas = arca[(arca["clase"] == "factura") & ~arca["a_mano"]]

    filas: list[tuple] = []    # (estado, índice del cobro, índice del comprobante, origen del cobro)
    libres = {"cobros": cobros, "facturas": facturas, **otros}

    def cruzar(estado: str, origen: str, claves: list[str], desde: int, hasta: int, solo=None) -> None:
        fac = libres["facturas"]
        pares = _emparejar(libres[origen], fac if solo is None else fac[solo(fac)], claves, desde, hasta)
        filas.extend((estado, i, f, origen) for i, f in pares.items())
        libres[origen] = libres[origen].drop(list(pares))
        libres["facturas"] = fac.drop(list(pares.values()))

    # Notas de crédito que anulan una factura anterior del mismo socio e importe
    creditos = arca[(arca["clase"] == "credito") & ~arca["a_mano"]]
    anuladas = _emparejar(facturas, creditos, ["dni", "centavos"], 0, DIAS_DEMORA)
    libres["facturas"] = facturas.drop(list(anuladas))

    # Primero lo facturado en término en las tres fuentes; recién después lo demorado.
    exacto = ["dni", "centavos"]
    cruzar(CON_FACTURA, "cobros", exacto, 0, DIAS_FACTURA)
    for estado in otros:
        cruzar(estado, estado, exacto, 0, DIAS_FACTURA)
    cruzar(DEMORA, "cobros", exacto, DIAS_FACTURA + 1, DIAS_DEMORA)
    for estado in otros:
        cruzar(estado, estado, exacto, DIAS_FACTURA + 1, DIAS_DEMORA)
    cruzar(DIFERENCIA, "cobros", ["dni"], 0, DIAS_FACTURA)
    cruzar(POR_IMPORTE, "cobros", ["centavos"], 0, DIAS_FACTURA, solo=lambda f: f["dni"].isna())

    # Lo que quedó sin pareja. Un cobro sin factura está "pendiente" si el archivo termina antes de su plazo.
    for i, fecha in libres["cobros"]["fecha"].items():
        vencido = pd.isna(fecha) or fecha + pd.Timedelta(days=DIAS_FACTURA) <= ultima
        filas.append((SIN_FACTURA if vencido else PENDIENTE, i, None, "cobros"))

    def comprobantes(estado: str, df: pd.DataFrame) -> None:
        filas.extend((estado, None, i, None) for i in df[df["fecha"].between(inicio, fin)].index)

    resto = libres["facturas"]
    primeros = resto["fecha"] < inicio + pd.Timedelta(days=DIAS_FACTURA)
    comprobantes(MES_ANTERIOR, resto[primeros])
    comprobantes(SIN_EXPLICAR, resto[~primeros])
    comprobantes(REVISAR, arca[arca["a_mano"] | (arca["clase"] == "debito")])
    comprobantes(NOTA_CREDITO, creditos)
    comprobantes(ANULADA, facturas.loc[list(anuladas)])

    return _resultado(periodo, arca, cobros, {"cobros": cobros, **otros}, filas)


def _resultado(periodo: date, arca: pd.DataFrame, cobros: pd.DataFrame, fuentes: dict[str, pd.DataFrame],
               filas: list[tuple]) -> ResultadoArca:
    t = pd.DataFrame(filas, columns=["estado", "cobro", "comprobante", "origen"])
    partes = []
    for origen, g in t.groupby("origen", dropna=False):
        if pd.notna(origen):
            g = g.join(fuentes[origen].rename(columns={"fecha": "fecha_cobro", "dni": "dni_cobro",
                                                       "centavos": "importe_cobro"}), on="cobro")
        partes.append(g)
    t = pd.concat(partes).join(
        arca[["fecha", "dni", "centavos", "factura", "cae"]].rename(
            columns={"fecha": "fecha_factura", "dni": "dni_factura", "centavos": "importe_factura"}),
        on="comprobante")
    for c in ("fecha_cobro", "dni_cobro", "importe_cobro", "sede", "id_boleta", "id_pago"):
        if c not in t:      # ningún cobro en el resultado
            t[c] = None
    t["dni"] = t["dni_cobro"].fillna(t["dni_factura"])
    # Monto de cada estado: el del cobro; si la fila es solo un comprobante, el facturado
    t["monto"] = t["importe_cobro"].fillna(t["importe_factura"]).astype("int64")

    totales = t.groupby("estado")["monto"].agg(["size", "sum"])
    estados = {s: {"cantidad": int(totales["size"].get(s, 0)), "monto": int(totales["sum"].get(s, 0)) / 100}
               for s in ESTADOS}

    por_sede = t[t["estado"] == SIN_FACTURA].groupby("sede")["monto"].agg(["size", "sum"])
    cobros_sede = cobros.groupby("sede").size()
    sin_factura = [{"sede": s, "cantidad": int(f["size"]), "monto": int(f["sum"]) / 100, "cobros": int(cobros_sede[s])}
                   for s, f in por_sede.sort_values("sum", ascending=False).iterrows()]

    d = t[~t["estado"].isin(SIN_DETALLE)].copy()
    d["orden"] = d["estado"].map(ESTADOS.index)
    d = d.sort_values(["orden", "monto"], ascending=[True, False], kind="stable")
    for c in ("fecha_cobro", "fecha_factura"):
        d[c] = pd.to_datetime(d[c]).dt.strftime("%d/%m/%Y")
    for c in ("importe_cobro", "importe_factura"):
        d[c] = pd.to_numeric(d[c]) / 100
    d = d[["estado", "sede", "dni", "fecha_cobro", "importe_cobro", "id_boleta", "id_pago",
           "fecha_factura", "importe_factura", "factura", "cae"]]
    detalle = d.astype(object).where(d.notna(), None).to_dict(orient="records")

    return ResultadoArca(
        periodo=f"{periodo:%Y-%m}",
        facturas_desde=f"{arca['fecha'].min():%Y-%m-%d}", facturas_hasta=f"{arca['fecha'].max():%Y-%m-%d}",
        cobros_cantidad=len(cobros), cobros_monto=int(cobros["centavos"].sum()) / 100,
        estados=estados, sin_factura_por_sede=sin_factura, detalle=detalle,
    )
