"""Validación del token, cliente de administración de Auth y rutas protegidas. Sin red ni base."""
import json
import time
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.auth import AuthNoDisponible, TokenInvalido, VerificadorJWT
from app.main import app, get_repo, get_verificador
from app.servicios import DatosUsuarioInvalidos, crear_usuario
from app.storage import ArchivoNoGuardado, StorageSupabase
from app.usuarios_auth import EmailEnUso, ErrorAuth, UsuariosAuthFalso, UsuariosAuthSupabase
from tests.sesion import URL, token, verificador

UID = str(uuid4())


def test_token_valido():
    assert verificador().usuario_id(token(UID)) == UID


@pytest.mark.parametrize("malo", [
    token(UID, exp=int(time.time()) - 60),                              # vencido
    token(UID, exp=None),                                               # sin vencimiento
    token(UID, iss="https://otro.supabase.co/auth/v1"),                 # de otro proyecto
    token(UID, aud="anon"),
    token(UID, clave=ec.generate_private_key(ec.SECP256R1())),          # firmado con otra clave
    token(UID, kid="desconocida"),
    token(UID, clave="x" * 40, alg="HS256"),                            # algoritmo no aceptado
    token("no-es-uuid"),
    jwt.encode({"sub": UID}, None, algorithm="none", headers={"kid": "k1"}),
    "cualquier cosa",
    "",
], ids=["vencido", "sin-exp", "emisor", "audiencia", "firma", "kid", "hs256", "sub", "none", "basura", "vacio"])
def test_token_invalido(malo):
    with pytest.raises(TokenInvalido):
        verificador().usuario_id(malo)


def test_sin_conexion_con_supabase_no_es_token_invalido():
    class SinRed(jwt.PyJWKClient):
        def fetch_data(self):
            raise jwt.PyJWKClientConnectionError("sin red")
    with pytest.raises(AuthNoDisponible):
        VerificadorJWT(URL, jwks=SinRed(URL)).usuario_id(token(UID))


def test_todas_las_rutas_piden_sesion():
    """Cubre también las rutas que se agreguen: solo /health es pública."""
    app.dependency_overrides[get_verificador] = verificador
    app.dependency_overrides[get_repo] = lambda: None
    try:
        cli = TestClient(app)
        rutas = [(m.upper(), r) for r, ops in app.openapi()["paths"].items() for m in ops if r != "/health"]
        assert len(rutas) >= 13
        for metodo, ruta in rutas:
            for parametro in ("conciliacion_id", "excepcion_id", "usuario_id"):
                ruta = ruta.replace("{%s}" % parametro, str(uuid4()))
            assert cli.request(metodo, ruta).status_code == 401, (metodo, ruta)
            # El header viejo ya no sirve
            assert cli.request(metodo, ruta, headers={"X-Sucursal-Id": str(uuid4())}).status_code == 401
    finally:
        app.dependency_overrides.clear()


def _auth(respuesta: httpx.Response, pedidos: list):
    def atender(req):
        pedidos.append(req)
        return respuesta
    return UsuariosAuthSupabase(URL, "sb_secret_x", transport=httpx.MockTransport(atender))


def test_cliente_de_auth():
    pedidos = []
    assert _auth(httpx.Response(200, json={"id": UID}), pedidos).crear("a@b.com", "secreta123") == UID
    _auth(httpx.Response(200, json={"id": UID}), pedidos).cambiar_password(UID, "otra12345")
    _auth(httpx.Response(200, json={}), pedidos).borrar(UID)
    assert [(p.method, p.url.path) for p in pedidos] == [
        ("POST", "/auth/v1/admin/users"), ("PUT", f"/auth/v1/admin/users/{UID}"),
        ("DELETE", f"/auth/v1/admin/users/{UID}")]
    assert pedidos[0].headers["apikey"] == "sb_secret_x" and "authorization" not in pedidos[0].headers
    assert json.loads(pedidos[0].content) == {"email": "a@b.com", "password": "secreta123", "email_confirm": True}

    with pytest.raises(EmailEnUso):
        _auth(httpx.Response(422, json={"error_code": "email_exists"}), []).crear("a@b.com", "secreta123")
    with pytest.raises(ErrorAuth):
        _auth(httpx.Response(500, text="<html>"), []).crear("a@b.com", "secreta123")


def test_bajar_de_storage(monkeypatch):
    storage = StorageSupabase(URL, "sb_secret_x")
    respuestas = iter([httpx.Response(200, content=b"xlsx"), httpx.Response(400, json={"error": "not_found"}),
                       httpx.Response(500)])

    def get(url, **kw):
        assert url == f"{URL}/storage/v1/object/reportes/s/2026-11/mp_a.xlsx" and kw["headers"]["apikey"] == "sb_secret_x"
        r = next(respuestas)
        r.request = httpx.Request("GET", url)
        return r
    monkeypatch.setattr(httpx, "get", get)
    assert storage.bajar("s/2026-11/mp_a.xlsx") == b"xlsx"
    with pytest.raises(ArchivoNoGuardado):
        storage.bajar("s/2026-11/mp_a.xlsx")
    with pytest.raises(httpx.HTTPStatusError):      # una caída de Storage no es "volvé a cargar el mes"
        storage.bajar("s/2026-11/mp_a.xlsx")


def test_si_falla_la_base_se_borra_la_cuenta():
    class RepoRoto:
        def crear_usuario(self, *a):
            raise RuntimeError("base caída")
    auth = UsuariosAuthFalso()
    with pytest.raises(RuntimeError):
        crear_usuario(RepoRoto(), auth, "s", "a@b.com", "Ana", "carga", "secreta123")
    assert auth.cuentas == {}


@pytest.mark.parametrize("email,nombre,rol,password", [
    ("sin-arroba", "Ana", "carga", "secreta123"), ("a@b.com", " ", "carga", "secreta123"),
    ("a@b.com", "Ana", "jefa", "secreta123"), ("a@b.com", "Ana", "carga", "corta"),
    ("a@b.com", "Ana", "carga", "ñ" * 40),
])
def test_datos_de_usuario_invalidos(email, nombre, rol, password):
    auth = UsuariosAuthFalso()
    with pytest.raises(DatosUsuarioInvalidos):
        crear_usuario(None, auth, "s", email, nombre, rol, password)
    assert auth.cuentas == {}
