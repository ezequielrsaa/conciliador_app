"""Acceso a datos (Postgres / Supabase) con psycopg.

Toda la SQL de la app vive acá: si se cambia de proveedor, se cambia este módulo.
El backend se conecta con el usuario de la base (salta RLS), por eso TODAS las consultas
filtran por sucursal_id explícitamente.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from typing import Callable, Iterator

import psycopg
from psycopg.rows import dict_row

from app.conciliacion import engine as e

ESTADOS_CONCILIACION = ("Revisar", "Reclamado", "Conciliado")
ESTADOS_RECLAMO = ("Pendiente", "Reclamado", "Resuelto", "Descartado")


class ArchivoRepetido(Exception):
    """Alguno de los archivos ya se cargó antes en esta sucursal."""


class MesYaCargado(Exception):
    """El mes ya tiene una conciliación (usar reemplazar=True)."""


class NoEncontrado(Exception):
    pass


# Mapeo excepción del motor -> columna de la tabla excepciones
_MAPEO_EXCEPCION = {
    "tipo": "tipo",
    e.COL_BOLETA: "id_boleta",
    e.COL_ID_PAGO: "id_pago",
    e.COL_DNI: "dni",
    e.COL_PERIODO: "periodo_boleta",
    e.COL_NEGOCIO: "negocio",
    e.COL_NEGOCIO_VENDEDOR: "negocio_vendedor",
    e.COL_PLAN: "plan",
    e.COL_FECHA_ORIGINAL: "fecha_original_pago",
    e.COL_FECHA_APROBACION: "fecha_aprobacion",
    e.COL_FECHA_ACREDITACION: "fecha_acreditacion",
    e.COL_PRECIO_FINAL: "precio_final",
    e.COL_MONTO_RECIBIDO: "monto_recibido",
    e.COL_COMISION_CADENA: "comision_cadena",
    f"dif_{e.COL_PRECIO_FINAL}": "dif_precio_final",
    f"dif_{e.COL_MONTO_RECIBIDO}": "dif_monto_recibido",
    f"dif_{e.COL_COMISION_CADENA}": "dif_comision_cadena",
    "exceso_comision": "exceso_comision",
}
_COLS_EXCEPCION = list(dict.fromkeys(_MAPEO_EXCEPCION.values()))

_COLS_RESUMEN = [
    "cobros_mp_cantidad", "cobros_mp_monto", "falta_en_bc_cantidad", "falta_en_bc_monto",
    "diferencia_cantidad", "diferencia_monto", "falta_en_mp_cantidad", "falta_en_mp_monto",
    "alerta_comision_cantidad", "alerta_comision_monto",
]


def _texto(v):
    return None if v is None else str(v)


class Repositorio:
    def __init__(self, database_url: str):
        self.database_url = database_url

    @contextmanager
    def _conexion(self) -> Iterator[psycopg.Connection]:
        # prepare_threshold=None: compatible con el pooler de Supabase (Supavisor)
        with psycopg.connect(self.database_url, row_factory=dict_row, prepare_threshold=None) as con:
            yield con  # commit al salir sin error, rollback si hay excepción

    # --- sucursales ---------------------------------------------------------
    def crear_sucursal(self, nombre: str) -> str:
        with self._conexion() as con:
            fila = con.execute(
                "insert into sucursales (nombre) values (%s) "
                "on conflict (nombre) do update set nombre = excluded.nombre returning id",
                (nombre,),
            ).fetchone()
            return str(fila["id"])

    # --- conciliaciones -----------------------------------------------------
    def guardar_conciliacion(
        self,
        sucursal_id: str,
        periodo: date,
        r: e.ResultadoConciliacion,
        archivo_mp: tuple[str, str],          # (nombre, sha256)
        archivo_bc: tuple[str, str],
        reemplazar: bool = False,
        antes_de_confirmar: Callable[[str], None] | None = None,
    ) -> str:
        """Guarda conciliación + resumen por negocio + excepciones en UNA transacción.

        `antes_de_confirmar(conciliacion_id)` corre dentro de la transacción (p. ej. subir los
        archivos a Storage): si falla, no queda nada guardado.
        """
        with self._conexion() as con:
            existente = con.execute(
                "select id, periodo from conciliaciones where sucursal_id = %s and periodo = %s",
                (sucursal_id, periodo),
            ).fetchone()
            if existente and not reemplazar:
                raise MesYaCargado(f"El mes {periodo:%Y-%m} ya está cargado.")

            repetido = con.execute(
                "select periodo from conciliaciones where sucursal_id = %s and periodo <> %s "
                "and (archivo_mp_sha256 in (%s, %s) or archivo_bc_sha256 in (%s, %s))",
                (sucursal_id, periodo, archivo_mp[1], archivo_bc[1], archivo_mp[1], archivo_bc[1]),
            ).fetchone()
            if repetido:
                raise ArchivoRepetido(
                    f"Alguno de los archivos ya se cargó en el mes {repetido['periodo']:%Y-%m}."
                )

            if existente:
                con.execute("delete from conciliaciones where id = %s", (existente["id"],))

            tm, tb, c = r.totales_mp, r.totales_bc_mp_cadena0, r.conteo_estados_mp
            fila = con.execute(
                """
                insert into conciliaciones (
                  sucursal_id, periodo, tolerancia,
                  archivo_mp_nombre, archivo_mp_sha256, archivo_bc_nombre, archivo_bc_sha256,
                  mp_cantidad, mp_precio_final, mp_comision_mp, mp_impuestos_mp, mp_monto_recibido,
                  bc_cantidad, bc_precio_final, bc_comision_mp, bc_impuestos_mp, bc_monto_recibido,
                  cant_ok, cant_diferencia, cant_falta_en_bc, cant_falta_en_mp,
                  cant_alerta_comision, exceso_comision
                ) values (%s,%s,%s, %s,%s,%s,%s, %s,%s,%s,%s,%s, %s,%s,%s,%s,%s, %s,%s,%s,%s, %s,%s)
                returning id
                """,
                (
                    sucursal_id, periodo, r.tolerancia,
                    archivo_mp[0], archivo_mp[1], archivo_bc[0], archivo_bc[1],
                    tm.cantidad, tm.precio_final, tm.comision_mp, tm.impuestos_mp, tm.monto_recibido,
                    tb.cantidad, tb.precio_final, tb.comision_mp, tb.impuestos_mp, tb.monto_recibido,
                    c[e.OK], c[e.DIFERENCIA], c[e.FALTA_EN_BC], r.faltan_en_mp,
                    r.alertas_comision, r.exceso_comision,
                ),
            ).fetchone()
            conc_id = str(fila["id"])

            with con.cursor() as cur:
                cur.executemany(
                    f"insert into resumen_negocio (conciliacion_id, sucursal_id, negocio, {', '.join(_COLS_RESUMEN)}) "
                    f"values (%s, %s, %s, {', '.join(['%s'] * len(_COLS_RESUMEN))})",
                    [(conc_id, sucursal_id, str(n["negocio"]), *[n.get(k, 0) for k in _COLS_RESUMEN])
                     for n in r.por_negocio],
                )
                filas_exc = []
                for x in r.excepciones:
                    fila_exc = {col: None for col in _COLS_EXCEPCION}
                    for origen, destino in _MAPEO_EXCEPCION.items():
                        if origen in x and x[origen] is not None:
                            fila_exc[destino] = x[origen]
                    for k in ("id_boleta", "id_pago", "dni", "periodo_boleta", "fecha_original_pago",
                              "fecha_aprobacion", "fecha_acreditacion"):
                        fila_exc[k] = _texto(fila_exc[k])
                    filas_exc.append((conc_id, sucursal_id, *[fila_exc[k] for k in _COLS_EXCEPCION]))
                cur.executemany(
                    f"insert into excepciones (conciliacion_id, sucursal_id, {', '.join(_COLS_EXCEPCION)}) "
                    f"values (%s, %s, {', '.join(['%s'] * len(_COLS_EXCEPCION))})",
                    filas_exc,
                )

            if antes_de_confirmar:
                antes_de_confirmar(conc_id)
            return conc_id

    def listar_conciliaciones(self, sucursal_id: str) -> list[dict]:
        with self._conexion() as con:
            return con.execute(
                # Faltantes en PRECIO FINAL (lo que pagó el socio; así los informa el tablero: nov = $765.800),
                # sumados desde excepciones. Monto conciliado en MONTO RECIBIDO, desde resumen_negocio.
                """
                select c.*,
                       coalesce(e.falta_en_bc_monto, 0) as falta_en_bc_monto,
                       coalesce(e.falta_en_mp_monto, 0) as falta_en_mp_monto,
                       coalesce(r.monto_conciliado, 0)  as monto_conciliado
                from conciliaciones c
                left join (
                    select conciliacion_id,
                           sum(cobros_mp_monto - falta_en_bc_monto - diferencia_monto) as monto_conciliado
                    from resumen_negocio
                    where sucursal_id = %s
                    group by conciliacion_id
                ) r on r.conciliacion_id = c.id
                left join (
                    select conciliacion_id,
                           sum(precio_final) filter (where tipo = 'Falta en BC')         as falta_en_bc_monto,
                           sum(precio_final) filter (where tipo = 'Falta en archivo MP') as falta_en_mp_monto
                    from excepciones
                    where sucursal_id = %s
                    group by conciliacion_id
                ) e on e.conciliacion_id = c.id
                where c.sucursal_id = %s
                order by c.periodo desc
                """,
                (sucursal_id, sucursal_id, sucursal_id),
            ).fetchall()

    def obtener_conciliacion(self, sucursal_id: str, conciliacion_id: str) -> dict:
        with self._conexion() as con:
            c = con.execute(
                "select * from conciliaciones where sucursal_id = %s and id = %s",
                (sucursal_id, conciliacion_id),
            ).fetchone()
            if not c:
                raise NoEncontrado("Conciliación no encontrada.")
            c["por_negocio"] = con.execute(
                "select * from resumen_negocio where conciliacion_id = %s "
                "order by alerta_comision_monto desc, falta_en_bc_monto desc, negocio",
                (conciliacion_id,),
            ).fetchall()
            c["alertas"] = con.execute(
                "select id, regla, negocio, mensaje, datos, creado_en from alertas "
                "where sucursal_id = %s and conciliacion_id = %s order by creado_en, id",
                (sucursal_id, conciliacion_id),
            ).fetchall()
            return c

    def listar_excepciones(self, sucursal_id: str, conciliacion_id: str, tipo: str | None = None) -> list[dict]:
        sql = "select * from excepciones where sucursal_id = %s and conciliacion_id = %s"
        params: list = [sucursal_id, conciliacion_id]
        if tipo:
            sql += " and tipo = %s"
            params.append(tipo)
        sql += " order by tipo, negocio, id_boleta"
        with self._conexion() as con:
            return con.execute(sql, params).fetchall()

    def actualizar_estado_conciliacion(self, sucursal_id: str, conciliacion_id: str, estado: str) -> dict:
        if estado not in ESTADOS_CONCILIACION:
            raise ValueError(f"Estado inválido: {estado}")
        with self._conexion() as con:
            fila = con.execute(
                "update conciliaciones set estado = %s where sucursal_id = %s and id = %s returning *",
                (estado, sucursal_id, conciliacion_id),
            ).fetchone()
            if not fila:
                raise NoEncontrado("Conciliación no encontrada.")
            return fila

    def actualizar_excepcion(
        self, sucursal_id: str, excepcion_id: str,
        estado_reclamo: str | None = None, nota: str | None = None,
    ) -> dict:
        if estado_reclamo is not None and estado_reclamo not in ESTADOS_RECLAMO:
            raise ValueError(f"Estado de reclamo inválido: {estado_reclamo}")
        with self._conexion() as con:
            fila = con.execute(
                "update excepciones set estado_reclamo = coalesce(%s, estado_reclamo), "
                "nota = coalesce(%s, nota) where sucursal_id = %s and id = %s returning *",
                (estado_reclamo, nota, sucursal_id, excepcion_id),
            ).fetchone()
            if not fila:
                raise NoEncontrado("Excepción no encontrada.")
            return fila
