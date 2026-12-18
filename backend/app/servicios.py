"""Casos de uso: lo que hacen la API y los scripts, sin depender de HTTP."""
from __future__ import annotations

import hashlib
import io
import re
from datetime import date

from app.conciliacion import conciliar_archivos
from app.db import Repositorio


class PeriodoInvalido(ValueError):
    pass


def parsear_periodo(texto: str) -> date:
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", texto.strip())
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise PeriodoInvalido(f"Periodo inválido '{texto}': usar AAAA-MM, por ejemplo 2026-11.")
    return date(int(m.group(1)), int(m.group(2)), 1)


def cargar_conciliacion(
    repo: Repositorio,
    storage,
    sucursal_id: str,
    mp: tuple[str, bytes],                 # (nombre de archivo, contenido)
    bc: tuple[str, bytes],
    periodo: str | None = None,
    tolerancia: float = 0.01,
    reemplazar: bool = False,
) -> dict:
    """Concilia los dos reportes y guarda el resultado. Devuelve el resumen guardado."""
    resultado = conciliar_archivos(io.BytesIO(mp[1]), io.BytesIO(bc[1]), tolerancia)

    if periodo is None:
        if not resultado.periodo:
            raise PeriodoInvalido("No se pudo detectar el mes del reporte; indicá el periodo (AAAA-MM).")
        periodo = resultado.periodo
    elif resultado.periodo and parsear_periodo(periodo) != parsear_periodo(resultado.periodo):
        raise PeriodoInvalido(
            f"Indicaste {periodo}, pero los cobros del archivo MP son de {resultado.periodo}."
        )
    fecha_periodo = parsear_periodo(periodo)

    sha_mp = hashlib.sha256(mp[1]).hexdigest()
    sha_bc = hashlib.sha256(bc[1]).hexdigest()

    def subir_originales(_conc_id: str) -> None:
        carpeta = f"{sucursal_id}/{fecha_periodo:%Y-%m}"
        storage.subir(f"{carpeta}/mp_{sha_mp[:12]}.xlsx", mp[1])
        storage.subir(f"{carpeta}/bc_{sha_bc[:12]}.xlsx", bc[1])

    conc_id = repo.guardar_conciliacion(
        sucursal_id, fecha_periodo, resultado,
        archivo_mp=(mp[0], sha_mp), archivo_bc=(bc[0], sha_bc),
        reemplazar=reemplazar, antes_de_confirmar=subir_originales,
    )
    return repo.obtener_conciliacion(sucursal_id, conc_id)
