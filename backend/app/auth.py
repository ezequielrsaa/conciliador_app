"""Validación del token de sesión (JWT) que emite Supabase Auth.

El token solo dice QUIÉN es. Sucursal, rol y si está activo se leen de la tabla `usuarios` en cada
pedido (ver get_usuario en app/main.py), así una baja o un cambio de rol rigen al instante.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import jwt

ALGORITMOS = ["ES256"]        # clave asimétrica del proyecto; no se aceptan firmas HS256
AUDIENCIA = "authenticated"   # tokens de usuarios que iniciaron sesión

ROLES = ("admin", "carga", "consulta")


class TokenInvalido(Exception):
    """Falta el token, venció o no lo firmó el proyecto."""


class AuthNoDisponible(Exception):
    """No se pudieron obtener las claves públicas de Supabase."""


@dataclass(frozen=True)
class Usuario:
    id: str
    sucursal_id: str
    email: str
    nombre: str | None
    rol: str
    activo: bool
    sucursal: str             # nombre, para mostrar


class VerificadorJWT:
    def __init__(self, supabase_url: str, jwks=None):
        self.emisor = f"{supabase_url.rstrip('/')}/auth/v1"
        # Guarda las claves en memoria y las vuelve a pedir cuando vencen o cambian.
        self.jwks = jwks or jwt.PyJWKClient(f"{self.emisor}/.well-known/jwks.json", timeout=10)

    def usuario_id(self, token: str) -> str:
        """Id del usuario (claim `sub`) si el token es válido; si no, TokenInvalido."""
        try:
            clave = self.jwks.get_signing_key_from_jwt(token)
            datos = jwt.decode(
                token, clave.key, algorithms=ALGORITMOS, audience=AUDIENCIA, issuer=self.emisor,
                leeway=10, options={"require": ["exp", "iss", "aud", "sub"]},
            )
            return str(UUID(datos["sub"]))
        except jwt.PyJWKClientConnectionError as ex:
            raise AuthNoDisponible("No se pudo verificar la sesión con Supabase.") from ex
        except (jwt.PyJWTError, ValueError) as ex:
            raise TokenInvalido("La sesión no es válida o venció. Volvé a ingresar.") from ex
