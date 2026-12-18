"""Aplica las migraciones pendientes de db/migrations/ en orden (cada una en su transacción).

Uso (desde backend/, con DATABASE_URL en ../.env):
    python -m scripts.aplicar_migraciones
    python -m scripts.aplicar_migraciones --ver      # solo lista aplicadas y pendientes
"""
import argparse
from pathlib import Path

import psycopg

from app.config import get_settings

CARPETA = Path(__file__).resolve().parents[2] / "db" / "migrations"


def aplicar(database_url: str, solo_ver: bool = False, carpeta: Path = CARPETA) -> list[str]:
    aplicadas_ahora = []
    with psycopg.connect(database_url, autocommit=True, prepare_threshold=None) as con:
        con.execute("create table if not exists schema_migrations ("
                    "nombre text primary key, aplicado_en timestamptz not null default now())")
        hechas = {f[0] for f in con.execute("select nombre from schema_migrations").fetchall()}
        for archivo in sorted(carpeta.glob("*.sql")):
            if archivo.name in hechas:
                print(f"  ya aplicada  {archivo.name}")
                continue
            if solo_ver:
                print(f"  PENDIENTE    {archivo.name}")
                continue
            with con.transaction():
                con.execute(archivo.read_text(encoding="utf-8"))
                con.execute("insert into schema_migrations (nombre) values (%s)", (archivo.name,))
            print(f"  aplicada     {archivo.name}")
            aplicadas_ahora.append(archivo.name)
    return aplicadas_ahora


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ver", action="store_true")
    a = p.parse_args()
    url = get_settings().database_url
    if not url:
        raise SystemExit("Falta DATABASE_URL en .env")
    aplicar(url, a.ver)


if __name__ == "__main__":
    main()
