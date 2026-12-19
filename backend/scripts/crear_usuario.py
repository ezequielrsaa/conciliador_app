"""Crea el primer admin de una sucursal. Los demás usuarios se crean desde el tablero.

Uso (desde backend/, con DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY y SUCURSAL_ID en ../.env):
    python -m scripts.crear_usuario email@ejemplo.com "Nombre"
    python -m scripts.crear_usuario email@ejemplo.com "Nombre" --rol consulta --sucursal <uuid>

La contraseña se pide al correr el script (no queda en el historial de la terminal).
"""
import argparse
import getpass

from app.auth import ROLES
from app.config import get_settings
from app.db import NoEncontrado, Repositorio
from app.servicios import DatosUsuarioInvalidos, crear_usuario
from app.usuarios_auth import EmailEnUso, ErrorAuth, UsuariosAuthSupabase


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("email")
    p.add_argument("nombre")
    p.add_argument("--rol", choices=ROLES, default="admin")
    p.add_argument("--sucursal", help="uuid; por defecto SUCURSAL_ID del .env")
    a = p.parse_args()

    s = get_settings()
    sucursal_id = a.sucursal or s.sucursal_id
    if not (s.database_url and s.supabase_url and s.supabase_service_role_key and sucursal_id):
        raise SystemExit("Faltan DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY o SUCURSAL_ID en .env")
    repo = Repositorio(s.database_url)
    try:
        print(f"Sucursal: {repo.nombre_sucursal(sucursal_id)} · rol: {a.rol} · {a.email}")
        password = getpass.getpass("Contraseña (no se ve al escribir): ")
        if getpass.getpass("Repetila: ") != password:
            raise SystemExit("Las contraseñas no coinciden. No se creó nada.")
        u = crear_usuario(repo, UsuariosAuthSupabase(s.supabase_url, s.supabase_service_role_key),
                          sucursal_id, a.email, a.nombre, a.rol, password)
    except (NoEncontrado, DatosUsuarioInvalidos, EmailEnUso, ErrorAuth) as ex:
        raise SystemExit(f"No se creó el usuario: {ex}") from ex
    print(f"Listo: {u['email']} ({u['rol']}).")


if __name__ == "__main__":
    main()
