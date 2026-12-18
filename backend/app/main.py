"""API del conciliador.

Correr (desde backend/):  uvicorn app.main:app --reload
Docs interactivas:         http://localhost:8000/docs

Sucursal: hasta tener login (etapa 6) se toma del header `X-Sucursal-Id` o de SUCURSAL_ID en .env.
"""
from __future__ import annotations

import io
from typing import Literal
from uuid import UUID

import pandas as pd
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.conciliacion import ReporteInvalido, conciliar_archivos
from app.config import get_settings
from app.db import (ArchivoRepetido, MesYaCargado, NoEncontrado, Repositorio)
from app.servicios import PeriodoInvalido, cargar_conciliacion
from app.storage import StorageNulo, StorageSupabase

app = FastAPI(title="Conciliador MP vs Reporte BC", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # frontend Vite en desarrollo
    allow_methods=["*"],
    allow_headers=["*"],
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# --- dependencias -------------------------------------------------------------
def get_repo() -> Repositorio:
    s = get_settings()
    if not s.database_url:
        raise HTTPException(503, "Falta DATABASE_URL en .env.")
    return Repositorio(s.database_url)


def get_storage():
    s = get_settings()
    if s.supabase_url and s.supabase_service_role_key:
        return StorageSupabase(s.supabase_url, s.supabase_service_role_key, s.storage_bucket)
    return StorageNulo()


def get_sucursal(x_sucursal_id: str | None = Header(default=None)) -> str:
    # TODO etapa 6: sacar la sucursal del JWT de Supabase Auth.
    sucursal = x_sucursal_id or get_settings().sucursal_id
    if not sucursal:
        raise HTTPException(400, "Falta la sucursal: header X-Sucursal-Id o SUCURSAL_ID en .env.")
    try:
        return str(UUID(sucursal))
    except ValueError as ex:
        raise HTTPException(400, "X-Sucursal-Id no es un UUID válido.") from ex


def _excel(hojas: dict[str, list[dict]], nombre: str) -> StreamingResponse:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        for hoja, filas in hojas.items():
            pd.DataFrame(filas).to_excel(w, sheet_name=hoja, index=False)
    buf.seek(0)
    return StreamingResponse(buf, media_type=XLSX,
                             headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


# --- endpoints ----------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    return {"ok": True}


async def _conciliar(archivo_mp: UploadFile, archivo_bc: UploadFile, tolerancia: float):
    try:
        mp = io.BytesIO(await archivo_mp.read())
        bc = io.BytesIO(await archivo_bc.read())
        return conciliar_archivos(mp, bc, tolerancia)
    except ReporteInvalido as ex:
        raise HTTPException(status_code=422, detail=str(ex)) from ex


@app.post("/conciliaciones/preview")
async def preview(
    archivo_mp: UploadFile = File(..., description="PROCESADOR MP COMISION CADENA 0 MM-AAAA.xlsx"),
    archivo_bc: UploadFile = File(..., description="REPORTE BC MM-AAAA.xlsx"),
    tolerancia: float = 0.01,
) -> dict:
    """Concilia los dos reportes y devuelve el resultado, sin guardar nada."""
    r = await _conciliar(archivo_mp, archivo_bc, tolerancia)
    return r.to_dict()


@app.post("/conciliaciones/preview/excepciones.xlsx")
async def preview_excel(archivo_mp: UploadFile = File(...), archivo_bc: UploadFile = File(...),
                        tolerancia: float = 0.01):
    """Igual que /preview, pero devuelve las excepciones como Excel para reclamar."""
    r = await _conciliar(archivo_mp, archivo_bc, tolerancia)
    return _excel({"Excepciones": r.excepciones, "Por negocio": r.por_negocio}, "excepciones.xlsx")


@app.post("/conciliaciones", status_code=201)
async def crear_conciliacion(
    archivo_mp: UploadFile = File(...),
    archivo_bc: UploadFile = File(...),
    periodo: str | None = Form(default=None, description="AAAA-MM. Si se omite, se detecta del archivo MP."),
    tolerancia: float = Form(default=0.01),
    reemplazar: bool = Form(default=False, description="Reemplaza el mes si ya estaba cargado."),
    repo: Repositorio = Depends(get_repo),
    storage=Depends(get_storage),
    sucursal_id: str = Depends(get_sucursal),
) -> dict:
    """Concilia, guarda el resultado (una transacción) y sube los originales a Storage."""
    try:
        return cargar_conciliacion(
            repo, storage, sucursal_id,
            mp=(archivo_mp.filename or "mp.xlsx", await archivo_mp.read()),
            bc=(archivo_bc.filename or "bc.xlsx", await archivo_bc.read()),
            periodo=periodo, tolerancia=tolerancia, reemplazar=reemplazar,
        )
    except (ReporteInvalido, PeriodoInvalido) as ex:
        raise HTTPException(422, str(ex)) from ex
    except (MesYaCargado, ArchivoRepetido) as ex:
        raise HTTPException(409, str(ex)) from ex


@app.get("/conciliaciones")
def listar_conciliaciones(repo: Repositorio = Depends(get_repo),
                          sucursal_id: str = Depends(get_sucursal)) -> list[dict]:
    """Histórico de la sucursal, el mes más nuevo primero."""
    return repo.listar_conciliaciones(sucursal_id)


@app.get("/conciliaciones/{conciliacion_id}")
def obtener_conciliacion(conciliacion_id: UUID, repo: Repositorio = Depends(get_repo),
                         sucursal_id: str = Depends(get_sucursal)) -> dict:
    try:
        return repo.obtener_conciliacion(sucursal_id, conciliacion_id)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex


@app.get("/conciliaciones/{conciliacion_id}/excepciones")
def listar_excepciones(conciliacion_id: UUID, tipo: str | None = None,
                       repo: Repositorio = Depends(get_repo),
                       sucursal_id: str = Depends(get_sucursal)) -> list[dict]:
    return repo.listar_excepciones(sucursal_id, conciliacion_id, tipo)


@app.get("/conciliaciones/{conciliacion_id}/excepciones.xlsx")
def excepciones_excel(conciliacion_id: UUID, repo: Repositorio = Depends(get_repo),
                      sucursal_id: str = Depends(get_sucursal)):
    try:
        c = repo.obtener_conciliacion(sucursal_id, conciliacion_id)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex
    exc = repo.listar_excepciones(sucursal_id, conciliacion_id)
    for fila in exc + c["por_negocio"]:
        for k in ("id", "conciliacion_id", "sucursal_id"):
            fila.pop(k, None)
    return _excel({"Excepciones": exc, "Por negocio": c["por_negocio"]},
                  f"excepciones_{c['periodo']:%Y-%m}.xlsx")


class CambioEstado(BaseModel):
    estado: Literal["Revisar", "Reclamado", "Conciliado"]


@app.patch("/conciliaciones/{conciliacion_id}")
def cambiar_estado(conciliacion_id: UUID, cambio: CambioEstado,
                   repo: Repositorio = Depends(get_repo),
                   sucursal_id: str = Depends(get_sucursal)) -> dict:
    try:
        return repo.actualizar_estado_conciliacion(sucursal_id, conciliacion_id, cambio.estado)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex


class CambioExcepcion(BaseModel):
    estado_reclamo: Literal["Pendiente", "Reclamado", "Resuelto", "Descartado"] | None = None
    nota: str | None = None


@app.patch("/excepciones/{excepcion_id}")
def cambiar_excepcion(excepcion_id: UUID, cambio: CambioExcepcion,
                      repo: Repositorio = Depends(get_repo),
                      sucursal_id: str = Depends(get_sucursal)) -> dict:
    try:
        return repo.actualizar_excepcion(sucursal_id, excepcion_id, cambio.estado_reclamo, cambio.nota)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex
