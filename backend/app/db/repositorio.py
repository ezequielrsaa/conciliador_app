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
from psycopg.types.json import Jsonb

from app import alertas as al
from app.auth import Usuario
from app.conciliacion import engine as e
from app.conciliacion.sedes import faltantes_por_sede

ESTADOS_CONCILIACION = ("Revisar", "Reclamado", "Conciliado")
ESTADOS_RECLAMO = ("Pendiente", "Reclamado", "Resuelto", "Descartado")


class ArchivoRepetido(Exception):
    """Alguno de los archivos ya se cargó antes en esta sucursal."""


class MesYaCargado(Exception):
    """El mes ya tiene una conciliación (usar reemplazar=True)."""


class NoEncontrado(Exception):
    pass


class UltimoAdmin(Exception):
    """La sucursal no puede quedarse sin un admin activo."""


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

_COLS_USUARIO = "id, email, nombre, rol, activo, creado_en"

# Nombre de quien hizo el último cambio. El alias de la tabla auditada tiene que ser `x`.
_JOIN_AUTOR = "left join usuarios u on u.id = x.actualizado_por and u.sucursal_id = x.sucursal_id"
_COL_AUTOR = "coalesce(u.nombre, u.email) as actualizado_por_nombre"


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

    def nombre_sucursal(self, sucursal_id: str) -> str:
        with self._conexion() as con:
            fila = con.execute("select nombre from sucursales where id = %s", (sucursal_id,)).fetchone()
            if not fila:
                raise NoEncontrado("Sucursal no encontrada.")
            return fila["nombre"]

    # --- usuarios -----------------------------------------------------------
    def usuario_de_sesion(self, usuario_id: str) -> Usuario | None:
        """Única consulta que no filtra por sucursal: es la que dice cuál es la del usuario logueado."""
        with self._conexion() as con:
            f = con.execute(
                "select u.id, u.sucursal_id, u.email, u.nombre, u.rol, u.activo, s.nombre as sucursal "
                "from usuarios u join sucursales s on s.id = u.sucursal_id where u.id = %s",
                (usuario_id,),
            ).fetchone()
        return Usuario(**{**f, "id": str(f["id"]), "sucursal_id": str(f["sucursal_id"])}) if f else None

    def listar_usuarios(self, sucursal_id: str) -> list[dict]:
        with self._conexion() as con:
            return con.execute(
                f"select {_COLS_USUARIO} from usuarios where sucursal_id = %s "
                "order by activo desc, lower(nombre), email",
                (sucursal_id,),
            ).fetchall()

    def obtener_usuario(self, sucursal_id: str, usuario_id: str) -> dict:
        with self._conexion() as con:
            fila = con.execute(
                f"select {_COLS_USUARIO} from usuarios where sucursal_id = %s and id = %s",
                (sucursal_id, usuario_id),
            ).fetchone()
            if not fila:
                raise NoEncontrado("Usuario no encontrado.")
            return fila

    def crear_usuario(self, usuario_id: str, sucursal_id: str, email: str, nombre: str, rol: str) -> dict:
        with self._conexion() as con:
            return con.execute(
                "insert into usuarios (id, sucursal_id, email, nombre, rol) values (%s, %s, %s, %s, %s) "
                f"returning {_COLS_USUARIO}",
                (usuario_id, sucursal_id, email, nombre, rol),
            ).fetchone()

    def actualizar_usuario(self, sucursal_id: str, usuario_id: str,
                           rol: str | None = None, activo: bool | None = None) -> dict:
        """Cambia rol y/o activo. UltimoAdmin si la sucursal se quedaría sin admin activo."""
        with self._conexion() as con:
            # Un cambio de usuarios por vez en la sucursal: dos admins no pueden sacarse el rol a la vez.
            con.execute("select id from sucursales where id = %s for update", (sucursal_id,))
            fila = con.execute(
                "update usuarios set rol = coalesce(%s, rol), activo = coalesce(%s, activo) "
                f"where sucursal_id = %s and id = %s returning {_COLS_USUARIO}",
                (rol, activo, sucursal_id, usuario_id),
            ).fetchone()
            if not fila:
                raise NoEncontrado("Usuario no encontrado.")
            admins = con.execute(
                "select count(*) as n from usuarios where sucursal_id = %s and rol = 'admin' and activo",
                (sucursal_id,),
            ).fetchone()["n"]
            if not admins:     # la excepción deshace el update
                raise UltimoAdmin("Tiene que quedar al menos un administrador activo en la sucursal.")
            return fila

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
        usuario_id: str | None = None,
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
                  cant_alerta_comision, exceso_comision, cargado_por
                ) values (%s,%s,%s, %s,%s,%s,%s, %s,%s,%s,%s,%s, %s,%s,%s,%s,%s, %s,%s,%s,%s, %s,%s, %s)
                returning id
                """,
                (
                    sucursal_id, periodo, r.tolerancia,
                    archivo_mp[0], archivo_mp[1], archivo_bc[0], archivo_bc[1],
                    tm.cantidad, tm.precio_final, tm.comision_mp, tm.impuestos_mp, tm.monto_recibido,
                    tb.cantidad, tb.precio_final, tb.comision_mp, tb.impuestos_mp, tb.monto_recibido,
                    c[e.OK], c[e.DIFERENCIA], c[e.FALTA_EN_BC], r.faltan_en_mp,
                    r.alertas_comision, r.exceso_comision, usuario_id,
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

            # Alertas del mes guardado y de los posteriores (dependen de este mes como historia).
            self._recalcular_alertas(con, sucursal_id, periodo)

            if antes_de_confirmar:
                antes_de_confirmar(conc_id)
            return conc_id

    # --- alertas (reglas en app/alertas.py) --------------------------------
    def recalcular_alertas(self, sucursal_id: str, desde: date | None = None) -> dict[date, int]:
        """Regenera las alertas de los meses >= `desde` (todos si es None). Devuelve {periodo: cantidad}."""
        with self._conexion() as con:
            return self._recalcular_alertas(con, sucursal_id, desde)

    def _recalcular_alertas(self, con: psycopg.Connection, sucursal_id: str,
                            desde: date | None) -> dict[date, int]:
        # Historia necesaria: hasta 12 meses antes del primer mes a recalcular.
        historia_desde = None
        if desde:
            historia_desde = date(desde.year - 1, desde.month, 1)
        meses = self._meses_para_alertas(con, sucursal_id, historia_desde)
        resultado: dict[date, int] = {}
        for conc_id, mes in meses:
            if desde and mes.periodo < desde:
                continue
            anteriores = [m for _, m in meses if m.periodo < mes.periodo]
            nuevas = al.generar_alertas(mes, anteriores)
            con.execute("delete from alertas where sucursal_id = %s and conciliacion_id = %s",
                        (sucursal_id, conc_id))
            for a in nuevas:  # clock_timestamp(): creado_en creciente = orden de las reglas
                con.execute(
                    "insert into alertas (conciliacion_id, sucursal_id, regla, negocio, mensaje, datos, creado_en) "
                    "values (%s, %s, %s, %s, %s, %s, clock_timestamp())",
                    (conc_id, sucursal_id, a.regla, a.negocio, a.mensaje, Jsonb(a.datos)),
                )
            resultado[mes.periodo] = len(nuevas)
        return resultado

    def _meses_para_alertas(self, con: psycopg.Connection, sucursal_id: str,
                            desde: date | None) -> list[tuple[str, al.MesAlertas]]:
        """Meses de la sucursal (>= desde), en orden, con lo que necesitan las reglas. Lee solo la base."""
        concs = con.execute(
            "select id, periodo, mp_cantidad from conciliaciones "
            "where sucursal_id = %s and (%s::date is null or periodo >= %s::date) order by periodo",
            (sucursal_id, desde, desde),
        ).fetchall()
        if not concs:
            return []
        ids = [c["id"] for c in concs]
        faltantes: dict = {i: [] for i in ids}
        for x in con.execute(
            "select conciliacion_id, tipo, negocio_vendedor, negocio, precio_final from excepciones "
            "where sucursal_id = %s and conciliacion_id = any(%s) and tipo = %s",
            (sucursal_id, ids, e.FALTA_EN_BC),
        ).fetchall():
            faltantes[x["conciliacion_id"]].append(x)
        comision: dict = {i: {} for i in ids}
        for n in con.execute(
            "select conciliacion_id, negocio, alerta_comision_cantidad, alerta_comision_monto "
            "from resumen_negocio where sucursal_id = %s and conciliacion_id = any(%s) "
            "and alerta_comision_cantidad > 0",
            (sucursal_id, ids),
        ).fetchall():
            comision[n["conciliacion_id"]][n["negocio"]] = (
                int(n["alerta_comision_cantidad"]), float(n["alerta_comision_monto"]))
        return [
            (str(c["id"]), al.MesAlertas(
                periodo=c["periodo"], mp_cantidad=int(c["mp_cantidad"]),
                faltantes_por_sede=faltantes_por_sede(faltantes[c["id"]]),
                comision_por_negocio=comision[c["id"]],
            ))
            for c in concs
        ]

    def listar_conciliaciones(self, sucursal_id: str) -> list[dict]:
        with self._conexion() as con:
            return con.execute(
                # Faltantes en PRECIO FINAL (lo que pagó el socio; así los informa el tablero: nov = $765.800),
                # sumados desde excepciones. Monto conciliado en MONTO RECIBIDO, desde resumen_negocio.
                """
                select c.*, coalesce(u.nombre, u.email) as actualizado_por_nombre,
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
                left join usuarios u on u.id = c.actualizado_por and u.sucursal_id = c.sucursal_id
                where c.sucursal_id = %s
                order by c.periodo desc
                """,
                (sucursal_id, sucursal_id, sucursal_id),
            ).fetchall()

    def obtener_conciliacion(self, sucursal_id: str, conciliacion_id: str) -> dict:
        with self._conexion() as con:
            c = con.execute(
                f"select x.*, {_COL_AUTOR} from conciliaciones x {_JOIN_AUTOR} "
                "where x.sucursal_id = %s and x.id = %s",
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
        sql = (f"select x.*, {_COL_AUTOR} from excepciones x {_JOIN_AUTOR} "
               "where x.sucursal_id = %s and x.conciliacion_id = %s")
        params: list = [sucursal_id, conciliacion_id]
        if tipo:
            sql += " and x.tipo = %s"
            params.append(tipo)
        sql += " order by x.tipo, x.negocio, x.id_boleta"
        with self._conexion() as con:
            return con.execute(sql, params).fetchall()

    def actualizar_estado_conciliacion(self, sucursal_id: str, conciliacion_id: str, estado: str,
                                       usuario_id: str | None = None) -> dict:
        if estado not in ESTADOS_CONCILIACION:
            raise ValueError(f"Estado inválido: {estado}")
        with self._conexion() as con:
            fila = con.execute(
                "with x as (update conciliaciones set estado = %s, actualizado_por = %s, actualizado_en = now() "
                "where sucursal_id = %s and id = %s returning *) "
                f"select x.*, {_COL_AUTOR} from x {_JOIN_AUTOR}",
                (estado, usuario_id, sucursal_id, conciliacion_id),
            ).fetchone()
            if not fila:
                raise NoEncontrado("Conciliación no encontrada.")
            return fila

    def actualizar_excepcion(
        self, sucursal_id: str, excepcion_id: str,
        estado_reclamo: str | None = None, nota: str | None = None, usuario_id: str | None = None,
    ) -> dict:
        if estado_reclamo is not None and estado_reclamo not in ESTADOS_RECLAMO:
            raise ValueError(f"Estado de reclamo inválido: {estado_reclamo}")
        with self._conexion() as con:
            fila = con.execute(
                "with x as (update excepciones set estado_reclamo = coalesce(%s, estado_reclamo), "
                "nota = coalesce(%s, nota), actualizado_por = %s, actualizado_en = now() "
                "where sucursal_id = %s and id = %s returning *) "
                f"select x.*, {_COL_AUTOR} from x {_JOIN_AUTOR}",
                (estado_reclamo, nota, usuario_id, sucursal_id, excepcion_id),
            ).fetchone()
            if not fila:
                raise NoEncontrado("Excepción no encontrada.")
            return fila
