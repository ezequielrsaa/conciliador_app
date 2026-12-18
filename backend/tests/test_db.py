"""Tests de la capa de datos y de la API con base real (Postgres común + stubs de Supabase).

Necesitan TEST_DATABASE_URL apuntando a una base VACÍA y descartable (se borra todo):
    docker run -d --rm --name pg-test -e POSTGRES_PASSWORD=test -p 5544:5432 postgres:16
    set TEST_DATABASE_URL=postgresql://postgres:test@127.0.0.1:5544/postgres
(5544 y no 5433: en la máquina de desarrollo el 5433 lo usa un PostgreSQL instalado en Windows.)
¡Nunca apuntarla a la base de Supabase de producción! Sin la variable, se saltean.
"""
import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import ArchivoRepetido, MesYaCargado, Repositorio
from app.main import app, get_repo, get_storage
from app.servicios import PeriodoInvalido, cargar_conciliacion
from app.storage import StorageNulo
from scripts.aplicar_migraciones import aplicar
from tests.test_api import xlsx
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
        con.execute("truncate sucursales, conciliaciones, resumen_negocio, excepciones, alertas cascade")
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


def test_api_completa(repo):
    suc = repo.crear_sucursal("API")
    app.dependency_overrides[get_repo] = lambda: repo
    app.dependency_overrides[get_storage] = lambda: StorageNulo()
    try:
        cli = TestClient(app, headers={"X-Sucursal-Id": suc})
        (n_mp, mp), (n_bc, bc) = reportes()
        files = {"archivo_mp": (n_mp, mp), "archivo_bc": (n_bc, bc)}
        r = cli.post("/conciliaciones", files=files)
        assert r.status_code == 201, r.text
        cid = r.json()["id"]
        assert cli.post("/conciliaciones", files=files).status_code == 409
        assert cli.post("/conciliaciones", files=files, data={"reemplazar": "true"}).status_code == 201
        lista = cli.get("/conciliaciones").json()
        assert len(lista) == 1
        cid = lista[0]["id"]
        assert cli.get(f"/conciliaciones/{cid}").json()["cant_falta_en_bc"] == 1
        exc = cli.get(f"/conciliaciones/{cid}/excepciones", params={"tipo": "Falta en BC"}).json()
        assert len(exc) == 1
        r = cli.patch(f"/excepciones/{exc[0]['id']}", json={"estado_reclamo": "Reclamado", "nota": "Mail a Romina"})
        assert r.json()["estado_reclamo"] == "Reclamado" and r.json()["nota"] == "Mail a Romina"
        assert cli.patch(f"/conciliaciones/{cid}", json={"estado": "Reclamado"}).json()["estado"] == "Reclamado"
        assert cli.patch(f"/conciliaciones/{cid}", json={"estado": "Otro"}).status_code == 422
        x = cli.get(f"/conciliaciones/{cid}/excepciones.xlsx")
        assert x.status_code == 200 and x.content[:2] == b"PK"
        assert cli.get(f"/conciliaciones/{cid}", headers={"X-Sucursal-Id": repo.crear_sucursal("Otra")}).status_code == 404
    finally:
        app.dependency_overrides.clear()
