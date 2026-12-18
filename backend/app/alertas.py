"""Alertas automáticas (etapa 5): funciones puras, sin DB ni HTTP.

Comparan un mes contra los meses ANTERIORES de la misma sucursal (periodos estrictamente menores).
Reglas y umbrales acordados (ver docs/modelo-datos.md):

| regla                     | agrupa por                         | se dispara si                                          | historia mínima |
|---------------------------|------------------------------------|--------------------------------------------------------|-----------------|
| faltantes_sede_nueva      | sede (negocio_vendedor → negocio)  | la sede tiene "Falta en BC" y ninguno en los 12 meses previos | 1 mes      |
| faltantes_fuera_de_rango  | sucursal                           | monto "Falta en BC" > promedio + 2 desvíos (12 meses)  | 3 meses y alguno con faltantes |
| comision_persistente      | Negocio (resumen_negocio)          | exceso de comisión N meses calendario seguidos         | 1 mes           |
| volumen_atipico           | sucursal                           | cobros MP se apartan ≥ 10 % del promedio (6 meses)     | 3 meses         |

Montos de faltantes en precio final (como el tablero). Mensajes en español rioplatense, números es-AR.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date

from app.conciliacion.sedes import FaltantesSede

FALTANTES_SEDE_NUEVA = "faltantes_sede_nueva"
FALTANTES_FUERA_DE_RANGO = "faltantes_fuera_de_rango"
COMISION_PERSISTENTE = "comision_persistente"
VOLUMEN_ATIPICO = "volumen_atipico"

VENTANA_FALTANTES = 12          # meses previos que se miran para faltantes
VENTANA_VOLUMEN = 6             # meses previos para el promedio de cobros
MESES_SEGUIDOS_COMISION = 2     # N de "comisión persistente" (incluye el mes actual)
HISTORIA_MINIMA_PROMEDIO = 3    # reglas con promedio
DESVIOS_FUERA_DE_RANGO = 2
UMBRAL_VOLUMEN = 0.10

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


@dataclass(frozen=True)
class MesAlertas:
    """Lo que las reglas necesitan saber de un mes ya conciliado."""
    periodo: date                                   # primer día del mes
    mp_cantidad: int
    faltantes_por_sede: list[FaltantesSede] = field(default_factory=list)   # solo "Falta en BC"
    comision_por_negocio: dict[str, tuple[int, float]] = field(default_factory=dict)  # negocio → (cant, exceso)

    @property
    def falta_en_bc_monto(self) -> float:
        return round(sum(s.monto for s in self.faltantes_por_sede), 2)

    @property
    def exceso_total(self) -> float:
        return round(sum(m for _, m in self.comision_por_negocio.values()), 2)


@dataclass(frozen=True)
class AlertaNueva:
    regla: str
    negocio: str | None
    mensaje: str
    datos: dict


# --- formato es-AR (sin depender del locale del servidor) ---------------------------------------
def _num(n: float) -> str:
    return f"{round(n):,}".replace(",", ".")


def _pesos(n: float) -> str:
    return "$" + _num(n)


def _pct(fraccion: float) -> str:
    return f"{round(fraccion * 100)} %"


def _cobros(n: int) -> str:
    return f"{_num(n)} {'cobro' if n == 1 else 'cobros'}"


def _meses_entre(posterior: date, anterior: date) -> int:
    return (posterior.year - anterior.year) * 12 + posterior.month - anterior.month


def _previos(actual: MesAlertas, anteriores: list[MesAlertas], ventana: int) -> list[MesAlertas]:
    """Meses estrictamente anteriores dentro de los `ventana` meses calendario previos, más nuevo primero."""
    return sorted((m for m in anteriores if 1 <= _meses_entre(actual.periodo, m.periodo) <= ventana),
                  key=lambda m: m.periodo, reverse=True)


def _historia(n: int, ventana: int) -> str:
    if n == 1:
        return "en el mes anterior cargado"
    if n >= ventana:
        return f"en los últimos {ventana} meses"
    return f"en los {n} meses anteriores cargados"


# --- reglas ------------------------------------------------------------------------------------
def faltantes_sede_nueva(actual: MesAlertas, anteriores: list[MesAlertas]) -> list[AlertaNueva]:
    previos = _previos(actual, anteriores, VENTANA_FALTANTES)
    if not previos:
        return []
    con_faltantes_antes = {s.sede for m in previos for s in m.faltantes_por_sede if s.cantidad > 0}
    res = []
    for s in actual.faltantes_por_sede:               # ya vienen de mayor a menor monto
        if s.cantidad == 0 or s.sede in con_faltantes_antes:
            continue
        verbo = "no aparece" if s.cantidad == 1 else "no aparecen"
        res.append(AlertaNueva(
            FALTANTES_SEDE_NUEVA, s.sede,
            f"{_cobros(s.cantidad)} de MP {verbo} en el Reporte BC ({_pesos(s.monto)}). "
            f"{_historia(len(previos), VENTANA_FALTANTES).capitalize()} esta sede no había tenido faltantes.",
            {"cantidad": s.cantidad, "monto": s.monto, "meses_previos": len(previos)},
        ))
    return res


def faltantes_fuera_de_rango(actual: MesAlertas, anteriores: list[MesAlertas]) -> list[AlertaNueva]:
    previos = _previos(actual, anteriores, VENTANA_FALTANTES)
    montos = [m.falta_en_bc_monto for m in previos]
    # Sin faltantes previos el promedio es 0 y saltaría siempre: eso ya lo avisa faltantes_sede_nueva.
    if len(montos) < HISTORIA_MINIMA_PROMEDIO or not any(montos):
        return []
    promedio, desvio = statistics.fmean(montos), statistics.pstdev(montos)
    limite = promedio + DESVIOS_FUERA_DE_RANGO * desvio
    monto = actual.falta_en_bc_monto
    if monto <= 0 or monto <= limite:
        return []
    return [AlertaNueva(
        FALTANTES_FUERA_DE_RANGO, None,
        f"{_pesos(monto)} en cobros que faltan en el Reporte BC, muy por encima de lo habitual "
        f"(promedio {_pesos(promedio)} {_historia(len(previos), VENTANA_FALTANTES)}).",
        {"monto": monto, "promedio": round(promedio, 2), "desvio": round(desvio, 2),
         "limite": round(limite, 2), "meses_previos": len(previos)},
    )]


def comision_persistente(actual: MesAlertas, anteriores: list[MesAlertas]) -> list[AlertaNueva]:
    por_periodo = {m.periodo: m for m in anteriores if m.periodo < actual.periodo}
    total = actual.exceso_total
    res = []
    orden = sorted(actual.comision_por_negocio.items(), key=lambda kv: (-kv[1][1], kv[0]))
    for negocio, (cantidad, monto) in orden:
        if cantidad <= 0:
            continue
        racha, periodo = 1, actual.periodo
        while True:                                   # meses calendario seguidos hacia atrás
            periodo = date(periodo.year - (periodo.month == 1), (periodo.month - 2) % 12 + 1, 1)
            previo = por_periodo.get(periodo)
            if not previo or previo.comision_por_negocio.get(negocio, (0, 0))[0] <= 0:
                break
            racha += 1
        if racha < MESES_SEGUIDOS_COMISION:
            continue
        participacion = monto / total if total else 0
        res.append(AlertaNueva(
            COMISION_PERSISTENTE, negocio.strip(),
            f"{racha} meses seguidos con comisión de cadena mayor al precio "
            f"({_cobros(cantidad)} y {_pesos(monto)} este mes). "
            f"Concentra el {_pct(participacion)} del exceso del mes.",
            {"meses_seguidos": racha, "cantidad": cantidad, "monto": monto,
             "participacion": round(participacion, 4)},
        ))
    return res


def volumen_atipico(actual: MesAlertas, anteriores: list[MesAlertas]) -> list[AlertaNueva]:
    previos = _previos(actual, anteriores, VENTANA_VOLUMEN)
    if len(previos) < HISTORIA_MINIMA_PROMEDIO:
        return []
    promedio = statistics.fmean(m.mp_cantidad for m in previos)
    if promedio <= 0:
        return []
    desvio = (actual.mp_cantidad - promedio) / promedio
    if round(abs(desvio), 6) < UMBRAL_VOLUMEN:        # redondeo: exactamente 10 % dispara
        return []
    sentido = "por encima" if desvio > 0 else "por debajo"
    return [AlertaNueva(
        VOLUMEN_ATIPICO, None,
        f"{_num(actual.mp_cantidad)} en {MESES[actual.periodo.month - 1]}, {_pct(abs(desvio))} {sentido} "
        f"del promedio {_historia(len(previos), VENTANA_VOLUMEN).replace('en ', 'de ', 1)} ({_num(promedio)}).",
        {"cantidad": actual.mp_cantidad, "promedio": round(promedio, 2), "desvio": round(desvio, 4),
         "meses_previos": len(previos)},
    )]


REGLAS = (faltantes_sede_nueva, faltantes_fuera_de_rango, comision_persistente, volumen_atipico)


def generar_alertas(actual: MesAlertas, anteriores: list[MesAlertas]) -> list[AlertaNueva]:
    """Todas las alertas del mes, en orden fijo de reglas. `anteriores` puede traer cualquier mes:
    cada regla usa solo los estrictamente anteriores que le corresponden."""
    return [a for regla in REGLAS for a in regla(actual, anteriores)]
