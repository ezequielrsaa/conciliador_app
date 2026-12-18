"""Regenera las alertas automáticas de la sucursal a partir de lo que ya está en la base.

No vuelve a leer los Excel: usa conciliaciones, excepciones y resumen_negocio. Sirve para meses cargados
antes de la etapa 5 o si cambian las reglas de app/alertas.py. Solo escribe en la tabla `alertas`.

Uso (desde backend/, con DATABASE_URL y SUCURSAL_ID en ../.env):
    python -m scripts.recalcular_alertas                 # todos los meses
    python -m scripts.recalcular_alertas --desde 2026-11
"""
import argparse

from app.config import get_settings
from app.db import Repositorio
from app.servicios import parsear_periodo


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--desde", metavar="AAAA-MM", help="Primer mes a recalcular (por defecto, todos).")
    a = p.parse_args()

    s = get_settings()
    if not (s.database_url and s.sucursal_id):
        raise SystemExit("Faltan DATABASE_URL y/o SUCURSAL_ID en .env")
    desde = parsear_periodo(a.desde) if a.desde else None

    resultado = Repositorio(s.database_url).recalcular_alertas(s.sucursal_id, desde)
    if not resultado:
        print("No hay meses cargados para recalcular.")
    for periodo, cantidad in resultado.items():
        print(f"{periodo:%Y-%m}: {cantidad} alerta(s)")


if __name__ == "__main__":
    main()
