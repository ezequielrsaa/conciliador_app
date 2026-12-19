"""Sesiones de prueba: un "Supabase Auth" con clave propia, sin red."""
import json
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from app.auth import VerificadorJWT

URL = "https://proyecto-test.supabase.co"
CLAVE = ec.generate_private_key(ec.SECP256R1())


class JwksLocal(jwt.PyJWKClient):
    """PyJWKClient real, pero con las claves en memoria."""

    def __init__(self):
        super().__init__(f"{URL}/auth/v1/.well-known/jwks.json")

    def fetch_data(self):
        publica = json.loads(ECAlgorithm.to_jwk(CLAVE.public_key()))
        return {"keys": [{**publica, "kid": "k1", "alg": "ES256", "use": "sig"}]}


def verificador() -> VerificadorJWT:
    return VerificadorJWT(URL, jwks=JwksLocal())


def token(usuario_id: str, clave=CLAVE, kid="k1", alg="ES256", **claims) -> str:
    ahora = int(time.time())
    datos = {"sub": usuario_id, "iss": f"{URL}/auth/v1", "aud": "authenticated", "role": "authenticated",
             "iat": ahora, "exp": ahora + 3600, **claims}
    return jwt.encode({k: v for k, v in datos.items() if v is not None}, clave, algorithm=alg, headers={"kid": kid})


def sesion(usuario_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(usuario_id)}"}
