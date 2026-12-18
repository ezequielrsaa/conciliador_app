"""Sede responsable de un faltante: funciones puras, sin DB ni HTTP.

Regla (decisión en CLAUDE.md, "Por qué negocio se muestra cada cosa"):
los faltantes (Falta en BC / Falta en archivo MP) se atribuyen a la SEDE que vendió y cobró,
`negocio_vendedor`; si viene vacío, se usa `negocio`. El exceso de comisión NO usa esta regla
(va por `Negocio`, como resumen_negocio).

⚠ La misma regla está en el frontend (frontend/src/lib/sedes.ts, solo para la interfaz).
   Si cambia, hay que cambiarla en los dos lados.

Lo usa la alerta "negocio con faltantes nuevos" (etapa 5), que se calcula al guardar la conciliación.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .engine import FALTA_EN_BC, FALTA_EN_MP

SIN_SEDE = "Sin sede"
TIPOS_FALTANTE = (FALTA_EN_BC, FALTA_EN_MP)


def _texto(v) -> str:
    """Texto sin espacios de los costados; None, NaN (celda vacía de pandas) y no-textos → ''."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def sede_de(negocio_vendedor, negocio) -> str:
    """Sede de un faltante: `negocio_vendedor`; si viene vacío, `negocio`; si los dos, "Sin sede"."""
    return _texto(negocio_vendedor) or _texto(negocio) or SIN_SEDE


@dataclass(frozen=True)
class FaltantesSede:
    sede: str
    cantidad: int
    monto: float  # suma de precio_final


def faltantes_por_sede(
    excepciones: Iterable[Mapping], tipos: Iterable[str] = (FALTA_EN_BC,)
) -> list[FaltantesSede]:
    """Agrupa excepciones (filas con las columnas de la tabla `excepciones`: tipo, negocio_vendedor,
    negocio, precio_final) por sede, solo de los `tipos` pedidos. Orden: mayor monto primero, luego nombre.
    """
    tipos = set(tipos)
    grupos: dict[str, list[float]] = {}
    for x in excepciones:
        if x.get("tipo") not in tipos:
            continue
        sede = sede_de(x.get("negocio_vendedor"), x.get("negocio"))
        precio = x.get("precio_final")
        precio = 0.0 if precio is None or (isinstance(precio, float) and math.isnan(precio)) else float(precio)
        grupos.setdefault(sede, []).append(precio)
    res = [FaltantesSede(sede, len(m), round(sum(m), 2)) for sede, m in grupos.items()]
    return sorted(res, key=lambda g: (-g.monto, g.sede))
