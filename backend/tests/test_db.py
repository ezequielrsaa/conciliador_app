"""Tests de la capa de datos y de la API con base real (Postgres común + stubs de Supabase).

Necesitan TEST_DATABASE_URL apuntando a una base VACÍA y descartable (se borra todo):
    docker run -d --rm --name pg-test -e POSTGRES_PASSWORD=test -p 5544:5432 postgres:16
    set TEST_DATABASE_URL=postgresql://postgres:test@127.0.0.1:5544/postgres
(5544 y no 5433: en la máquina de desarrollo el 5433 lo usa un PostgreSQL instalado en Windows.)
¡Nunca apuntarla a la base de Supabase de producción! Sin la variable, se saltean.
"""
import io
import os
from pathlib import Path

import pandas as pd
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import ArchivoRepetido, MesYaCargado, Repositorio
from app.main import app, get_repo, get_storage, get_usuarios_auth, get_verificador
from app.servicios import PeriodoInvalido, cargar_conciliacion
from app.storage import ArchivoNoGuardado, StorageNulo
from app.usuarios_auth import UsuariosAuthFalso
from scripts.aplicar_migraciones import aplicar
from tests.sesion import sesion, verificador
from tests.test_api import xlsx
from tests.test_arca import CIERRE, factura, xlsx_arca
from tests.test_engine import fila

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL no definida")
DB = Path(__file__).resolve().parents[2] / "db"


@pytest.fixture(scope="module")
def base():
    with psycopg.connect(URL, autocommit=True) as con:
        con.execute("drop schema if exists public cascade; drop schema if exists auth cascade; "
                    "drop schema if exists storage cascade; create schema public;")
        con.execute((DB / "test_stubs.sql").read_text(encoding="utf-8"))
    aplicar(URL)
    return URL


@pytest.fixture
def repo(base):
    with psycopg.connect(base, autocommit=True) as con:
        con.execute("truncate sucursales, conciliaciones, resumen_negocio, excepciones, alertas, auth.users cascade")
    return Repositorio(base)


def reportes(mes="11", extra_mp=0, limpio=False):
    """MP con 1 OK, 1 diferencia, 1 falta en BC; BC con 1 falta en MP y 1 alerta de comisión.
    limpio=True: solo el cobro OK (sin faltantes ni alerta de comisión)."""
    f = lambda b, **k: {**fila(b, **k), "Fecha de Aprobación": f"05/{mes}/2026", "Negocio vendedor": "Sede A"}
    extra = [f(f"x{i}") for i in range(extra_mp)]
    if limpio:
        return ("mp.xlsx", xlsx([f("a")] + extra)), ("bc.xlsx", xlsx([f("a")] + extra))
    mp = [f("a"), f("b", monto=90.0), f("c")] + extra
    bc = [f("a"), f("b"), f("z"), f("k", precio=15.0, cadena=8850.0)] + extra
    return ("mp.xlsx", xlsx(mp)), ("bc.xlsx", xlsx(bc))


def test_guardar_y_leer(repo):
    suc = repo.crear_sucursal("Test")
    mp, bc = reportes()
    c = cargar_conciliacion(repo, StorageNulo(), suc, mp, bc)
    assert f"{c['periodo']:%Y-%m}" == "2026-11"           # detectado del archivo
    assert (c["cant_ok"], c["cant_diferencia"], c["cant_falta_en_bc"], c["cant_falta_en_mp"],
            c["cant_alerta_comision"]) == (1, 1, 1, 1, 1)
    assert float(c["exceso_comision"]) == 8835
    assert c["por_negocio"][0]["negocio"] == "Sede A"
    exc = repo.listar_excepciones(suc, str(c["id"]))
    assert sorted(x["tipo"] for x in exc) == sorted(
        ["Falta en BC", "Diferencia de importe", "Falta en archivo MP", "Comisión cadena > Precio final"])
    dif = next(x for x in exc if x["tipo"] == "Diferencia de importe")
    assert float(dif["dif_monto_recibido"]) == -5
    assert repo.listar_conciliaciones(suc)[0]["id"] == c["id"]


def test_listado_con_montos_y_detalle_con_alertas(repo):
    suc = repo.crear_sucursal("Test")
    mp, bc = reportes()
    c = cargar_conciliacion(repo, StorageNulo(), suc, mp, bc)
    fila_listado = repo.listar_conciliaciones(suc)[0]
    # a = OK (recibido 95), b = diferencia, c = falta en BC, z = falta en MP (precio final 100)
    assert float(fila_listado["monto_conciliado"]) == 95          # monto recibido
    assert float(fila_listado["falta_en_bc_monto"]) == 100        # precio final
    assert float(fila_listado["falta_en_mp_monto"]) == 100
    detalle = repo.obtener_conciliacion(suc, str(c["id"]))
    assert detalle["alertas"] == []


def _reglas(repo, suc, periodo):
    c = next(x for x in repo.listar_conciliaciones(suc) if f"{x['periodo']:%Y-%m}" == periodo)
    return [a["regla"] for a in repo.obtener_conciliacion(suc, str(c["id"]))["alertas"]]


def test_alertas_al_guardar_y_recalculo_de_meses_posteriores(repo):
    suc = repo.crear_sucursal("Test")
    nov_mp, nov_bc = reportes("11")
    cargar_conciliacion(repo, StorageNulo(), suc, nov_mp, nov_bc)
    assert _reglas(repo, suc, "2026-11") == []                      # sin historia: nada

    # Octubre "limpio" cargado DESPUÉS: noviembre se recalcula y la sede pasa a tener faltantes nuevos.
    oct_mp, oct_bc = reportes("10", extra_mp=1, limpio=True)
    cargar_conciliacion(repo, StorageNulo(), suc, oct_mp, oct_bc)
    assert _reglas(repo, suc, "2026-10") == []
    assert _reglas(repo, suc, "2026-11") == ["faltantes_sede_nueva"]
    c = next(x for x in repo.listar_conciliaciones(suc) if f"{x['periodo']:%Y-%m}" == "2026-11")
    [a] = repo.obtener_conciliacion(suc, str(c["id"]))["alertas"]
    assert a["negocio"] == "Sede A" and a["datos"]["cantidad"] == 1
    assert a["mensaje"].startswith("1 cobro de MP no aparece en el Reporte BC ($100).")

    # Reemplazar octubre con problemas: en nov ya no es sede nueva y aparece comisión persistente.
    oct_mp, oct_bc = reportes("10", extra_mp=2)
    cargar_conciliacion(repo, StorageNulo(), suc, oct_mp, oct_bc, reemplazar=True)
    assert _reglas(repo, suc, "2026-11") == ["comision_persistente"]

    # El script recalcula todo y da lo mismo.
    assert {f"{p:%Y-%m}": n for p, n in repo.recalcular_alertas(suc).items()} == {"2026-10": 0, "2026-11": 1}
    assert _reglas(repo, suc, "2026-11") == ["comision_persistente"]


def test_alertas_aisladas_por_sucursal(repo):
    a, b = repo.crear_sucursal("A"), repo.crear_sucursal("B")
    oct_mp, oct_bc = reportes("10", extra_mp=1, limpio=True)
    cargar_conciliacion(repo, StorageNulo(), b, oct_mp, oct_bc)     # la historia es de B, no de A
    nov_mp, nov_bc = reportes("11")
    cargar_conciliacion(repo, StorageNulo(), a, nov_mp, nov_bc)
    assert _reglas(repo, a, "2026-11") == []


def test_mes_repetido_y_reemplazo(repo):
    suc = repo.crear_sucursal("Test")
    mp, bc = reportes()
    cargar_conciliacion(repo, StorageNulo(), suc, mp, bc)
    with pytest.raises(MesYaCargado):
        cargar_conciliacion(repo, StorageNulo(), suc, mp, bc)
    c2 = cargar_conciliacion(repo, StorageNulo(), suc, mp, bc, reemplazar=True)
    assert len(repo.listar_conciliaciones(suc)) == 1
    assert len(repo.listar_excepciones(suc, str(c2["id"]))) == 4


def test_archivo_repetido_en_otro_mes(repo):
    suc = repo.crear_sucursal("Test")
    mp, bc = reportes()
    cargar_conciliacion(repo, StorageNulo(), suc, mp, bc, periodo="2026-11")
    _, bc_oct = reportes(mes="10")
    mp_oct, _ = reportes(mes="10")
    with pytest.raises(ArchivoRepetido):     # mismo BC de noviembre cargado como octubre
        cargar_conciliacion(repo, StorageNulo(), suc, mp_oct, bc, periodo="2026-10")
    cargar_conciliacion(repo, StorageNulo(), suc, mp_oct, bc_oct, periodo="2026-10")
    assert len(repo.listar_conciliaciones(suc)) == 2


def test_periodo_que_no_coincide(repo):
    suc = repo.crear_sucursal("Test")
    mp, bc = reportes()
    with pytest.raises(PeriodoInvalido):
        cargar_conciliacion(repo, StorageNulo(), suc, mp, bc, periodo="2026-10")


def test_falla_storage_no_guarda_nada(repo):
    class StorageRoto:
        def subir(self, *a, **k):
            raise RuntimeError("Storage caído")
    suc = repo.crear_sucursal("Test")
    mp, bc = reportes()
    with pytest.raises(RuntimeError):
        cargar_conciliacion(repo, StorageRoto(), suc, mp, bc)
    assert repo.listar_conciliaciones(suc) == []


def test_sucursales_aisladas(repo):
    a, b = repo.crear_sucursal("A"), repo.crear_sucursal("B")
    mp, bc = reportes()
    c = cargar_conciliacion(repo, StorageNulo(), a, mp, bc)
    assert repo.listar_conciliaciones(b) == []
    assert repo.listar_excepciones(b, str(c["id"])) == []


PASSWORD = "provisoria-1"


@pytest.fixture
def api(repo):
    """API con base real, Supabase Auth simulado y sin Storage."""
    auth = UsuariosAuthFalso()
    app.dependency_overrides[get_repo] = lambda: repo
    app.dependency_overrides[get_storage] = lambda: StorageNulo()
    app.dependency_overrides[get_verificador] = verificador
    app.dependency_overrides[get_usuarios_auth] = lambda: auth
    yield auth
    app.dependency_overrides.clear()


def _con_auth_users(uid, email):
    with psycopg.connect(URL, autocommit=True) as con:
        con.execute("insert into auth.users (id, email) values (%s, %s)", (uid, email))
    return uid


def crear_cuenta(auth, email):
    """Supabase crea la fila de auth.users al crear la cuenta; acá se agrega a mano."""
    return _con_auth_users(auth.crear(email, PASSWORD), email)


def ingresar(repo, auth, suc, rol, email=None) -> TestClient:
    email = email or f"{rol}-{suc[:8]}@test.com"
    uid = crear_cuenta(auth, email)
    repo.crear_usuario(uid, suc, email, f"Nombre {rol}", rol)
    cli = TestClient(app, headers=sesion(uid))
    cli.uid = uid
    return cli


def archivos(mes="11"):
    mp, bc = reportes(mes)
    return {"archivo_mp": mp, "archivo_bc": bc}


def test_api_completa(repo, api):
    suc = repo.crear_sucursal("API")
    cli = ingresar(repo, api, suc, "carga")
    files = archivos()
    r = cli.post("/conciliaciones", files=files)
    assert r.status_code == 201, r.text
    assert r.json()["cargado_por"] == cli.uid
    assert cli.post("/conciliaciones", files=files).status_code == 409
    assert cli.post("/conciliaciones", files=files, data={"reemplazar": "true"}).status_code == 201
    lista = cli.get("/conciliaciones").json()
    assert len(lista) == 1 and lista[0]["actualizado_en"] is None
    cid = lista[0]["id"]
    assert cli.get(f"/conciliaciones/{cid}").json()["cant_falta_en_bc"] == 1
    exc = cli.get(f"/conciliaciones/{cid}/excepciones", params={"tipo": "Falta en BC"}).json()
    assert len(exc) == 1
    r = cli.patch(f"/excepciones/{exc[0]['id']}", json={"estado_reclamo": "Reclamado", "nota": "Mail a Romina"})
    assert r.json()["estado_reclamo"] == "Reclamado" and r.json()["nota"] == "Mail a Romina"
    assert cli.patch(f"/excepciones/{exc[0]['id']}", json={}).status_code == 422
    assert cli.patch(f"/conciliaciones/{cid}", json={"estado": "Reclamado"}).json()["estado"] == "Reclamado"
    assert cli.patch(f"/conciliaciones/{cid}", json={"estado": "Otro"}).status_code == 422
    x = cli.get(f"/conciliaciones/{cid}/excepciones.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    columnas = set(pd.read_excel(io.BytesIO(x.content)).columns)
    assert "id_boleta" in columnas and not any(c.startswith("actualizado") for c in columnas)


class StorageMemoria:
    def __init__(self):
        self.archivos = {}

    def subir(self, ruta, contenido, tipo=None):
        self.archivos[ruta] = contenido

    def bajar(self, ruta):
        if ruta not in self.archivos:
            raise ArchivoNoGuardado(ruta)
        return self.archivos[ruta]


def test_mp_vs_arca(repo, api):
    storage = StorageMemoria()
    app.dependency_overrides[get_storage] = lambda: storage
    suc = repo.crear_sucursal("Test")
    cli, consulta = ingresar(repo, api, suc, "carga"), ingresar(repo, api, suc, "consulta")
    ajeno = ingresar(repo, api, repo.crear_sucursal("Otra"), "admin")
    cid = cli.post("/conciliaciones", files=archivos()).json()["id"]
    antes = cli.get("/conciliaciones").json()

    # El mes tiene 3 cobros de MP del DNI 1, por $100
    comprobantes = [factura(i, "1") for i in range(2)] + [factura(10 + i, "7") for i in range(201)]
    files = {"archivo_arca": ("arca.xlsx", xlsx_arca([*comprobantes, CIERRE]))}
    ruta = f"/conciliaciones/{cid}/arca"
    r = cli.post(ruta, files=files)
    assert r.status_code == 200, r.text
    assert r.json()["estados"]["Con factura"]["cantidad"] == 2
    assert r.json()["estados"]["Cobro sin factura"]["cantidad"] == 1
    assert r.json()["estados"]["Factura sin explicar"]["cantidad"] == 201
    assert len(r.json()["detalle"]) == 1 + 200                                       # recortado en pantalla
    x = cli.post(f"{ruta}/excepciones.xlsx", files=files)
    assert len(pd.read_excel(io.BytesIO(x.content), engine="openpyxl")) == 1 + 201    # completo en el Excel
    assert cli.get("/conciliaciones").json() == antes                                # no guarda nada

    for r_ in (ruta, f"{ruta}/excepciones.xlsx"):
        assert consulta.post(r_, files=files).status_code == 403
        assert ajeno.post(r_, files=files).status_code == 404
    assert cli.post(ruta, files={"archivo_arca": ("x.xlsx", xlsx_arca([]))}).status_code == 422
    assert cli.post(ruta, files={"archivo_arca": ("x.xlsx", b"no es un excel")}).status_code == 422

    for roto in ({k: b"otra cosa" for k in storage.archivos}, {}):
        storage.archivos = roto
        r = cli.post(ruta, files=files)
        assert r.status_code == 409 and "11/2026" in r.json()["detail"]


def test_auditoria(repo, api):
    suc = repo.crear_sucursal("Test")
    carga, admin = ingresar(repo, api, suc, "carga"), ingresar(repo, api, suc, "admin")
    cid = carga.post("/conciliaciones", files=archivos()).json()["id"]
    ids = [x["id"] for x in carga.get(f"/conciliaciones/{cid}/excepciones").json()]

    r = carga.patch(f"/excepciones/{ids[0]}", json={"nota": "x"}).json()
    assert (r["actualizado_por"], r["actualizado_por_nombre"]) == (carga.uid, "Nombre carga") and r["actualizado_en"]
    admin.patch(f"/excepciones/{ids[0]}", json={"estado_reclamo": "Resuelto"})       # queda el último
    filas = {x["id"]: x for x in carga.get(f"/conciliaciones/{cid}/excepciones").json()}
    assert filas[ids[0]]["actualizado_por_nombre"] == "Nombre admin" and filas[ids[0]]["nota"] == "x"
    assert filas[ids[1]]["actualizado_por"] is None and filas[ids[1]]["actualizado_en"] is None

    r = admin.patch(f"/conciliaciones/{cid}", json={"estado": "Conciliado"}).json()
    assert r["actualizado_por_nombre"] == "Nombre admin"
    for c in (admin.get("/conciliaciones").json()[0], admin.get(f"/conciliaciones/{cid}").json()):
        assert c["actualizado_por"] == admin.uid and c["actualizado_por_nombre"] == "Nombre admin"


def test_permisos_por_rol(repo, api):
    suc = repo.crear_sucursal("Test")
    clis = {rol: ingresar(repo, api, suc, rol) for rol in ("consulta", "carga", "admin")}
    cid = clis["carga"].post("/conciliaciones", files=archivos()).json()["id"]
    eid = clis["carga"].get(f"/conciliaciones/{cid}/excepciones").json()[0]["id"]
    otro = ingresar(repo, api, suc, "consulta", "otro@test.com").uid

    ver, editar, administrar = {"consulta", "carga", "admin"}, {"carga", "admin"}, {"admin"}
    matriz = [
        (ver, "GET", "/yo", {}),
        (ver, "GET", "/conciliaciones", {}),
        (ver, "GET", f"/conciliaciones/{cid}", {}),
        (ver, "GET", f"/conciliaciones/{cid}/excepciones", {}),
        (ver, "GET", f"/conciliaciones/{cid}/excepciones.xlsx", {}),
        (editar, "POST", "/conciliaciones/preview", {"files": archivos()}),
        (editar, "POST", "/conciliaciones/preview/excepciones.xlsx", {"files": archivos()}),
        (editar, "POST", "/conciliaciones", {"files": archivos("10"), "data": {"reemplazar": "true"}}),
        (editar, "PATCH", f"/conciliaciones/{cid}", {"json": {"estado": "Reclamado"}}),
        (editar, "PATCH", f"/excepciones/{eid}", {"json": {"nota": "x"}}),
        (administrar, "GET", "/usuarios", {}),
        (administrar, "PATCH", f"/usuarios/{otro}", {"json": {"activo": False}}),
        (administrar, "POST", f"/usuarios/{otro}/password", {"json": {"password": "nueva-1234"}}),
    ]
    for permitidos, metodo, ruta, kw in matriz:
        for rol, cli in clis.items():
            r = cli.request(metodo, ruta, **kw)
            assert (r.status_code < 300) if rol in permitidos else (r.status_code == 403), (rol, metodo, ruta, r.text)
    alta = {"email": "n@test.com", "nombre": "N", "rol": "admin", "password": PASSWORD}
    for rol in ("consulta", "carga"):
        assert clis[rol].post("/usuarios", json=alta).status_code == 403


def test_una_sucursal_no_ve_ni_toca_la_otra(repo, api):
    a, b = (ingresar(repo, api, repo.crear_sucursal(n), "admin") for n in "AB")
    cid = a.post("/conciliaciones", files=archivos()).json()["id"]
    eid = a.get(f"/conciliaciones/{cid}/excepciones").json()[0]["id"]
    assert b.get("/conciliaciones").json() == []
    assert b.get(f"/conciliaciones/{cid}").status_code == 404
    assert b.get(f"/conciliaciones/{cid}/excepciones").json() == []
    assert b.get(f"/conciliaciones/{cid}/excepciones.xlsx").status_code == 404
    assert b.patch(f"/conciliaciones/{cid}", json={"estado": "Conciliado"}).status_code == 404
    assert b.patch(f"/excepciones/{eid}", json={"nota": "x"}).status_code == 404
    assert [u["id"] for u in b.get("/usuarios").json()] == [b.uid]
    assert b.patch(f"/usuarios/{a.uid}", json={"activo": False}).status_code == 404
    assert b.post(f"/usuarios/{a.uid}/password", json={"password": "robada-123"}).status_code == 404
    assert api.cuentas[a.uid][1] == PASSWORD
    assert a.get(f"/conciliaciones/{cid}").json()["estado"] == "Revisar"


def test_baja_y_cuenta_sin_perfil(repo, api):
    suc = repo.crear_sucursal("Test")
    admin, carga = ingresar(repo, api, suc, "admin"), ingresar(repo, api, suc, "carga")
    assert carga.get("/conciliaciones").status_code == 200
    assert admin.patch(f"/usuarios/{carga.uid}", json={"activo": False}).json()["activo"] is False
    assert carga.get("/conciliaciones").status_code == 403          # con el mismo token
    admin.patch(f"/usuarios/{carga.uid}", json={"activo": True, "rol": "consulta"})
    assert carga.get("/yo").json()["rol"] == "consulta"
    # Alguien que se registró por su cuenta en Supabase no tiene fila en `usuarios`
    ajeno = TestClient(app, headers=sesion(crear_cuenta(api, "ajeno@test.com")))
    assert ajeno.get("/yo").status_code == 403


def test_alta_de_usuarios(repo, api, monkeypatch):
    suc = repo.crear_sucursal("Test")
    admin = ingresar(repo, api, suc, "admin")
    # En Supabase la cuenta y auth.users son lo mismo
    monkeypatch.setattr(api, "crear", lambda email, _p, crear=api.crear: _con_auth_users(crear(email, _p), email))
    alta = {"email": " Nueva@Test.com ", "nombre": "Nueva", "rol": "carga", "password": PASSWORD}
    r = admin.post("/usuarios", json=alta)
    assert r.status_code == 201, r.text
    assert r.json()["email"] == "nueva@test.com" and "password" not in r.json()
    nueva = TestClient(app, headers=sesion(r.json()["id"]))
    yo = nueva.get("/yo").json()
    assert (yo["rol"], yo["sucursal"], yo["sucursal_id"]) == ("carga", "Test", suc)
    assert admin.post("/usuarios", json=alta).status_code == 409
    assert admin.post("/usuarios", json={**alta, "email": "x@test.com", "password": "corta"}).status_code == 422
    assert admin.post("/usuarios", json={**alta, "email": "x@test.com", "rol": "jefa"}).status_code == 422
    assert admin.post(f"/usuarios/{r.json()['id']}/password", json={"password": "otra-12345"}).status_code == 204
    assert api.cuentas[r.json()["id"]][1] == "otra-12345"


def test_ultimo_admin(repo, api):
    suc = repo.crear_sucursal("Test")
    admin = ingresar(repo, api, suc, "admin")
    for cambio in ({"activo": False}, {"rol": "consulta"}):
        assert admin.patch(f"/usuarios/{admin.uid}", json=cambio).status_code == 409
    assert admin.get("/yo").json()["rol"] == "admin"                # no quedó a medias
    otro = ingresar(repo, api, suc, "admin", "otro@test.com")
    assert admin.patch(f"/usuarios/{otro.uid}", json={"activo": False}).status_code == 200
    assert admin.patch(f"/usuarios/{admin.uid}", json={"rol": "carga"}).status_code == 409   # el inactivo no cuenta


# --- RLS: lo que vería alguien que entra directo a la API REST de Supabase con su sesión --------------
TABLAS = ("sucursales", "usuarios", "conciliaciones", "resumen_negocio", "excepciones")


def _como(con, uid, rol="authenticated"):
    con.execute(f"set local role {rol}")
    con.execute("select set_config('request.jwt.claim.sub', %s, true)", (uid or "",))


def test_rls(repo, api):
    a, b = (ingresar(repo, api, repo.crear_sucursal(n), "admin") for n in "AB")
    for cli in (a, b):
        assert cli.post("/conciliaciones", files=archivos()).status_code == 201
    suc_a = a.get("/yo").json()["sucursal_id"]

    def leer(uid, tabla, rol="authenticated"):
        col = "id" if tabla == "sucursales" else "sucursal_id"
        with psycopg.connect(URL) as con:
            _como(con, uid, rol)
            return {str(f[0]) for f in con.execute(f"select {col} from {tabla}")}

    for tabla in TABLAS:
        assert leer(a.uid, tabla) == {suc_a}, tabla
        assert leer(None, tabla) == set(), tabla
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            leer(None, tabla, "anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with psycopg.connect(URL) as con:
            _como(con, a.uid)
            con.execute("select * from schema_migrations")

    for sql in ("update conciliaciones set exceso_comision = 0", "update excepciones set nota = 'x'",
                "update usuarios set rol = 'admin'", "delete from conciliaciones",
                "insert into sucursales (nombre) values ('x')", "truncate alertas"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), psycopg.connect(URL) as con:
            _como(con, a.uid)
            con.execute(sql)

    with psycopg.connect(URL, autocommit=True) as con:
        con.execute("update usuarios set activo = false where id = %s", (a.uid,))
    for tabla in TABLAS:
        assert leer(a.uid, tabla) == set(), tabla
