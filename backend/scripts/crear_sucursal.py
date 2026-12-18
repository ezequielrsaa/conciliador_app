"""Crea una sucursal (o devuelve la existente con ese nombre) y muestra su id.

Uso:  python -m scripts.crear_sucursal "Sport Club - Cobranza"
Copiá el id en SUCURSAL_ID del .env.
"""
import sys

from app.config import get_settings
from app.db import Repositorio


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit('Uso: python -m scripts.crear_sucursal "Nombre de la sucursal"')
    url = get_settings().database_url
    if not url:
        raise SystemExit("Falta DATABASE_URL en .env")
    print(Repositorio(url).crear_sucursal(sys.argv[1]))


if __name__ == "__main__":
    main()
