"""Cuentas de acceso en Supabase Auth (API de administración, solo desde el backend).

Acá viven el email y la contraseña. Sucursal, nombre, rol y activo están en la tabla `usuarios`.
"""
from __future__ import annotations

from uuid import uuid4

import httpx

from app.storage import headers_clave_secreta


class EmailEnUso(Exception):
    """Ya hay una cuenta con ese email."""


class ErrorAuth(Exception):
    """Supabase Auth rechazó el pedido o no respondió. El mensaje se puede mostrar."""


class UsuariosAuthSupabase:
    def __init__(self, supabase_url: str, service_role_key: str, transport: httpx.BaseTransport | None = None):
        self.url = f"{supabase_url.rstrip('/')}/auth/v1/admin/users"
        self.headers = headers_clave_secreta(service_role_key)
        self.transport = transport     # solo para tests

    def _pedir(self, metodo: str, ruta: str = "", **kw) -> dict:
        try:
            with httpx.Client(transport=self.transport, timeout=20) as cli:
                r = cli.request(metodo, self.url + ruta, headers=self.headers, **kw)
        except httpx.HTTPError as ex:
            raise ErrorAuth("No se pudo conectar con el servicio de usuarios.") from ex
        if r.is_success:
            return r.json() if r.content else {}
        try:
            codigo = r.json().get("error_code")
        except ValueError:
            codigo = None
        if codigo in ("email_exists", "user_already_exists"):
            raise EmailEnUso("Ya hay una cuenta con ese email.")
        if codigo == "weak_password":
            raise ErrorAuth("La contraseña es demasiado débil: probá con una más larga.")
        raise ErrorAuth(f"El servicio de usuarios respondió con un error ({codigo or r.status_code}).")

    def crear(self, email: str, password: str) -> str:
        # email_confirm: la cuenta la crea un admin, no hace falta mail de confirmación.
        return self._pedir("POST", json={"email": email, "password": password, "email_confirm": True})["id"]

    def cambiar_password(self, usuario_id: str, password: str) -> None:
        self._pedir("PUT", f"/{usuario_id}", json={"password": password})

    def borrar(self, usuario_id: str) -> None:
        self._pedir("DELETE", f"/{usuario_id}")


class UsuariosAuthFalso:
    """Para tests: cuentas en memoria."""

    def __init__(self):
        self.cuentas: dict[str, tuple[str, str]] = {}

    def crear(self, email: str, password: str) -> str:
        if any(e == email for e, _ in self.cuentas.values()):
            raise EmailEnUso("Ya hay una cuenta con ese email.")
        uid = str(uuid4())
        self.cuentas[uid] = (email, password)
        return uid

    def cambiar_password(self, usuario_id: str, password: str) -> None:
        self.cuentas[usuario_id] = (self.cuentas[usuario_id][0], password)

    def borrar(self, usuario_id: str) -> None:
        del self.cuentas[usuario_id]
