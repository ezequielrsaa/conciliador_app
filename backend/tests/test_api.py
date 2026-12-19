import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.auth import Usuario
from app.main import app, get_usuario
from tests.test_engine import fila

client = TestClient(app)


def xlsx(filas) -> bytes:
    """Arma un .xlsx con el formato real: dos filas vacías y encabezados en la fila 3."""
    buf = io.BytesIO()
    df = pd.DataFrame(filas)
    with pd.ExcelWriter(buf) as w:
        df.to_excel(w, index=False, startrow=2)
    return buf.getvalue()


@pytest.fixture
def con_sesion():
    """Usuario 'carga' ya validado: acá se prueba la conciliación, no el login (test_auth.py)."""
    app.dependency_overrides[get_usuario] = lambda: Usuario("u", "s", "a@b.com", "Ana", "carga", True, "Test")
    yield
    app.dependency_overrides.clear()


def test_health():
    assert client.get("/health").json() == {"ok": True}


def test_preview(con_sesion):
    files = {
        "archivo_mp": ("mp.xlsx", xlsx([fila("a"), fila("b")])),
        "archivo_bc": ("bc.xlsx", xlsx([fila("a"), fila("k", precio=15.0, cadena=8850.0)])),
    }
    r = client.post("/conciliaciones/preview", files=files)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["conteo_estados_mp"]["Falta en BC"] == 1
    assert body["alertas_comision"] == 1


def test_reporte_invalido(con_sesion):
    files = {
        "archivo_mp": ("mp.xlsx", xlsx([{"otra": 1}])),
        "archivo_bc": ("bc.xlsx", xlsx([fila("a")])),
    }
    r = client.post("/conciliaciones/preview", files=files)
    assert r.status_code == 422
