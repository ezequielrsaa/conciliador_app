// Tipos de lo que devuelve la API (backend/app/main.py). Los montos llegan como number.

export type EstadoConciliacion = 'Revisar' | 'Reclamado' | 'Conciliado'
export type EstadoReclamo = 'Pendiente' | 'Reclamado' | 'Resuelto' | 'Descartado'
export type TipoExcepcion =
  | 'Falta en BC'
  | 'Diferencia de importe'
  | 'Falta en archivo MP'
  | 'Comisión cadena > Precio final'

export interface Conciliacion {
  id: string
  periodo: string // "AAAA-MM-01"
  estado: EstadoConciliacion
  tolerancia: number
  archivo_mp_nombre: string
  archivo_bc_nombre: string
  mp_cantidad: number
  mp_monto_recibido: number
  bc_cantidad: number
  cant_ok: number
  cant_diferencia: number
  cant_falta_en_bc: number
  cant_falta_en_mp: number
  cant_alerta_comision: number
  exceso_comision: number
  cargado_en: string
  // Solo en GET /conciliaciones. Faltantes en precio final; conciliado en monto recibido.
  falta_en_bc_monto: number
  falta_en_mp_monto: number
  monto_conciliado: number
}

export interface ResumenNegocio {
  negocio: string
  cobros_mp_cantidad: number
  cobros_mp_monto: number
  falta_en_bc_cantidad: number
  falta_en_bc_monto: number
  diferencia_cantidad: number
  diferencia_monto: number
  falta_en_mp_cantidad: number
  falta_en_mp_monto: number
  alerta_comision_cantidad: number
  alerta_comision_monto: number
}

export interface Alerta {
  id: string
  regla: string
  negocio: string | null
  mensaje: string
}

export interface DetalleConciliacion extends Omit<Conciliacion,
  'falta_en_bc_monto' | 'falta_en_mp_monto' | 'monto_conciliado'> {
  por_negocio: ResumenNegocio[]
  alertas: Alerta[]
}

export interface Excepcion {
  id: string
  tipo: TipoExcepcion
  id_boleta: string
  id_pago: string | null
  dni: string | null
  periodo_boleta: string | null
  negocio: string | null
  negocio_vendedor: string | null
  plan: string | null
  fecha_aprobacion: string | null
  precio_final: number | null
  monto_recibido: number | null
  comision_cadena: number | null
  dif_monto_recibido: number | null
  exceso_comision: number | null
  estado_reclamo: EstadoReclamo
  nota: string | null
}
