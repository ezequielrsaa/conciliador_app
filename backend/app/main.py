"""API del conciliador.

Correr (desde backend/):  uvicorn app.main:app --reload
Docs interactivas:         http://localhost:8000/docs

Todas las rutas salvo /health piden `Authorization: Bearer <token de Supabase Auth>`. La sucursal y el rol
salen de la tabla `usuarios`. Ver = cualquier rol; cargar y editar = admin y carga; usuarios = admin.
"""
from __future__ import annotations

import io
from collections import Counter
from functools import lru_cache
from typing import Literal
from uuid import UUID

import pandas as pd
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, model_validator

from app.auth import AuthNoDisponible, TokenInvalido, Usuario, VerificadorJWT
from app.conciliacion import ReporteInvalido, conciliar_archivos
from app.conciliacion.arca import ResultadoArca
from app.config import get_settings
from app.db import (ArchivoRepetido, MesYaCargado, NoEncontrado, Repositorio, UltimoAdmin)
from app.servicios import (DatosUsuarioInvalidos, OriginalesNoDisponibles, PeriodoInvalido, cargar_conciliacion,
                           conciliar_con_arca, crear_usuario, validar_password)
from app.storage import StorageNulo, StorageSupabase
from app.usuarios_auth import EmailEnUso, ErrorAuth, UsuariosAuthSupabase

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


@lru_cache
def _verificador(supabase_url: str) -> VerificadorJWT:     # uno por proceso: guarda las claves públicas
    return VerificadorJWT(supabase_url)


def get_verificador() -> VerificadorJWT:
    url = get_settings().supabase_url
    if not url:
        raise HTTPException(503, "Falta SUPABASE_URL en .env.")
    return _verificador(url)


def get_usuarios_auth():
    s = get_settings()
    if not (s.supabase_url and s.supabase_service_role_key):
        raise HTTPException(503, "Faltan SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY en .env.")
    return UsuariosAuthSupabase(s.supabase_url, s.supabase_service_role_key)


def get_usuario(credencial: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
                verificador: VerificadorJWT = Depends(get_verificador),
                repo: Repositorio = Depends(get_repo)) -> Usuario:
    """Usuario logueado. Cualquier rol activo puede ver los datos de su sucursal."""
    try:
        if credencial is None:
            raise TokenInvalido("Ingresá con tu usuario.")
        usuario = repo.usuario_de_sesion(verificador.usuario_id(credencial.credentials))
    except TokenInvalido as ex:
        raise HTTPException(401, str(ex), headers={"WWW-Authenticate": "Bearer"}) from ex
    except AuthNoDisponible as ex:
        raise HTTPException(503, str(ex)) from ex
    if usuario is None or not usuario.activo:
        raise HTTPException(403, "Tu usuario no tiene acceso. Hablá con quien administra la sucursal.")
    return usuario


def requiere_rol(*roles: str):
    def dependencia(usuario: Usuario = Depends(get_usuario)) -> Usuario:
        if usuario.rol not in roles:
            raise HTTPException(403, "Tu usuario no tiene permiso para hacer esto.")
        return usuario
    return dependencia


puede_cargar = requiere_rol("admin", "carga")
es_admin = requiere_rol("admin")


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


@app.post("/conciliaciones/preview", dependencies=[Depends(puede_cargar)])
async def preview(
    archivo_mp: UploadFile = File(..., description="PROCESADOR MP COMISION CADENA 0 MM-AAAA.xlsx"),
    archivo_bc: UploadFile = File(..., description="REPORTE BC MM-AAAA.xlsx"),
    tolerancia: float = 0.01,
) -> dict:
    """Concilia los dos reportes y devuelve el resultado, sin guardar nada."""
    r = await _conciliar(archivo_mp, archivo_bc, tolerancia)
    return r.to_dict()


@app.post("/conciliaciones/preview/excepciones.xlsx", dependencies=[Depends(puede_cargar)])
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
    usuario: Usuario = Depends(puede_cargar),
) -> dict:
    """Concilia, guarda el resultado (una transacción) y sube los originales a Storage."""
    try:
        return cargar_conciliacion(
            repo, storage, usuario.sucursal_id,
            mp=(archivo_mp.filename or "mp.xlsx", await archivo_mp.read()),
            bc=(archivo_bc.filename or "bc.xlsx", await archivo_bc.read()),
            periodo=periodo, tolerancia=tolerancia, reemplazar=reemplazar,
            usuario_id=usuario.id,
        )
    except (ReporteInvalido, PeriodoInvalido) as ex:
        raise HTTPException(422, str(ex)) from ex
    except (MesYaCargado, ArchivoRepetido) as ex:
        raise HTTPException(409, str(ex)) from ex


@app.get("/conciliaciones")
def listar_conciliaciones(repo: Repositorio = Depends(get_repo),
                          usuario: Usuario = Depends(get_usuario)) -> list[dict]:
    """Histórico de la sucursal, el mes más nuevo primero."""
    return repo.listar_conciliaciones(usuario.sucursal_id)


@app.get("/conciliaciones/{conciliacion_id}")
def obtener_conciliacion(conciliacion_id: UUID, repo: Repositorio = Depends(get_repo),
                         usuario: Usuario = Depends(get_usuario)) -> dict:
    try:
        return repo.obtener_conciliacion(usuario.sucursal_id, conciliacion_id)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex


@app.get("/conciliaciones/{conciliacion_id}/excepciones")
def listar_excepciones(conciliacion_id: UUID, tipo: str | None = None,
                       repo: Repositorio = Depends(get_repo),
                       usuario: Usuario = Depends(get_usuario)) -> list[dict]:
    return repo.listar_excepciones(usuario.sucursal_id, conciliacion_id, tipo)


@app.get("/conciliaciones/{conciliacion_id}/excepciones.xlsx")
def excepciones_excel(conciliacion_id: UUID, repo: Repositorio = Depends(get_repo),
                      usuario: Usuario = Depends(get_usuario)):
    try:
        c = repo.obtener_conciliacion(usuario.sucursal_id, conciliacion_id)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex
    exc = repo.listar_excepciones(usuario.sucursal_id, conciliacion_id)
    for fila in exc + c["por_negocio"]:
        for k in ("id", "conciliacion_id", "sucursal_id",
                  "actualizado_por", "actualizado_en", "actualizado_por_nombre"):
            fila.pop(k, None)
    return _excel({"Excepciones": exc, "Por negocio": c["por_negocio"]},
                  f"excepciones_{c['periodo']:%Y-%m}.xlsx")


# --- MP vs ARCA (por ahora sin guardar: falta validar las reglas con facturas reales) ---
FILAS_POR_ESTADO = 200     # en pantalla; el Excel las trae todas


def _cruce_arca(conciliacion_id: UUID, archivo_arca: UploadFile = File(..., description="Mis Comprobantes Emitidos"),
                repo: Repositorio = Depends(get_repo), storage=Depends(get_storage),
                usuario: Usuario = Depends(puede_cargar)) -> ResultadoArca:
    try:
        return conciliar_con_arca(repo, storage, usuario.sucursal_id, conciliacion_id, archivo_arca.file.read())
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex
    except ReporteInvalido as ex:
        raise HTTPException(422, str(ex)) from ex
    except OriginalesNoDisponibles as ex:
        raise HTTPException(409, str(ex)) from ex


@app.post("/conciliaciones/{conciliacion_id}/arca")
def cruzar_con_arca(r: ResultadoArca = Depends(_cruce_arca)) -> dict:
    """Cruza un mes ya cargado contra las facturas de ARCA, sin guardar nada."""
    vistas: Counter = Counter()
    detalle = []
    for fila in r.detalle:
        vistas[fila["estado"]] += 1
        if vistas[fila["estado"]] <= FILAS_POR_ESTADO:
            detalle.append(fila)
    return {**r.to_dict(), "detalle": detalle}


@app.post("/conciliaciones/{conciliacion_id}/arca/excepciones.xlsx")
def cruzar_con_arca_excel(r: ResultadoArca = Depends(_cruce_arca)):
    """Igual que /arca, con todo el detalle en Excel."""
    resumen = [{"estado": estado, **v} for estado, v in r.estados.items()]
    return _excel({"Detalle": r.detalle, "Resumen": resumen, "Sin factura por sede": r.sin_factura_por_sede},
                  f"mp_vs_arca_{r.periodo}.xlsx")


def _pide_un_cambio(cambio: BaseModel) -> BaseModel:
    if all(v is None for v in cambio.model_dump().values()):
        raise ValueError("No hay ningún cambio para guardar.")
    return cambio


class CambioEstado(BaseModel):
    estado: Literal["Revisar", "Reclamado", "Conciliado"]


@app.patch("/conciliaciones/{conciliacion_id}")
def cambiar_estado(conciliacion_id: UUID, cambio: CambioEstado,
                   repo: Repositorio = Depends(get_repo),
                   usuario: Usuario = Depends(puede_cargar)) -> dict:
    try:
        return repo.actualizar_estado_conciliacion(usuario.sucursal_id, conciliacion_id, cambio.estado, usuario.id)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex


class CambioExcepcion(BaseModel):
    estado_reclamo: Literal["Pendiente", "Reclamado", "Resuelto", "Descartado"] | None = None
    nota: str | None = None

    pide_un_cambio = model_validator(mode="after")(_pide_un_cambio)


@app.patch("/excepciones/{excepcion_id}")
def cambiar_excepcion(excepcion_id: UUID, cambio: CambioExcepcion,
                      repo: Repositorio = Depends(get_repo),
                      usuario: Usuario = Depends(puede_cargar)) -> dict:
    try:
        return repo.actualizar_excepcion(usuario.sucursal_id, excepcion_id, cambio.estado_reclamo, cambio.nota,
                                         usuario.id)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex


# --- usuarios -----------------------------------------------------------------
@app.get("/yo")
def yo(usuario: Usuario = Depends(get_usuario)) -> Usuario:
    """Quién soy: nombre, sucursal y rol. El tablero lo usa para saber qué mostrar."""
    return usuario


Rol = Literal["admin", "carga", "consulta"]


class UsuarioNuevo(BaseModel):
    email: str
    nombre: str
    rol: Rol
    password: str


class CambioUsuario(BaseModel):
    rol: Rol | None = None
    activo: bool | None = None

    pide_un_cambio = model_validator(mode="after")(_pide_un_cambio)


class PasswordNueva(BaseModel):
    password: str


@app.get("/usuarios")
def listar_usuarios(repo: Repositorio = Depends(get_repo), admin: Usuario = Depends(es_admin)) -> list[dict]:
    return repo.listar_usuarios(admin.sucursal_id)


@app.post("/usuarios", status_code=201)
def alta_usuario(nuevo: UsuarioNuevo, repo: Repositorio = Depends(get_repo),
                 admin: Usuario = Depends(es_admin), auth=Depends(get_usuarios_auth)) -> dict:
    """Crea un usuario en la sucursal del admin, con una contraseña provisoria."""
    try:
        return crear_usuario(repo, auth, admin.sucursal_id, nuevo.email, nuevo.nombre, nuevo.rol, nuevo.password)
    except DatosUsuarioInvalidos as ex:
        raise HTTPException(422, str(ex)) from ex
    except EmailEnUso as ex:
        raise HTTPException(409, str(ex)) from ex
    except ErrorAuth as ex:
        raise HTTPException(502, str(ex)) from ex


@app.patch("/usuarios/{usuario_id}")
def cambiar_usuario(usuario_id: UUID, cambio: CambioUsuario, repo: Repositorio = Depends(get_repo),
                    admin: Usuario = Depends(es_admin)) -> dict:
    """Cambia el rol, o da de baja / reactiva (activo)."""
    try:
        return repo.actualizar_usuario(admin.sucursal_id, usuario_id, cambio.rol, cambio.activo)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex
    except UltimoAdmin as ex:
        raise HTTPException(409, str(ex)) from ex


@app.post("/usuarios/{usuario_id}/password", status_code=204)
def cambiar_password(usuario_id: UUID, nueva: PasswordNueva, repo: Repositorio = Depends(get_repo),
                     admin: Usuario = Depends(es_admin), auth=Depends(get_usuarios_auth)) -> None:
    """Pone una contraseña provisoria nueva (por ejemplo, si la persona la olvidó)."""
    try:
        repo.obtener_usuario(admin.sucursal_id, usuario_id)     # solo usuarios de la propia sucursal
        validar_password(nueva.password)
        auth.cambiar_password(str(usuario_id), nueva.password)
    except NoEncontrado as ex:
        raise HTTPException(404, str(ex)) from ex
    except DatosUsuarioInvalidos as ex:
        raise HTTPException(422, str(ex)) from ex
    except ErrorAuth as ex:
        raise HTTPException(502, str(ex)) from ex
