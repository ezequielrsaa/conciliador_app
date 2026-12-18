// Único punto de contacto con la API. En la etapa 6 el header X-Sucursal-Id se reemplaza por el JWT.
import type {
  Conciliacion, DetalleConciliacion, EstadoConciliacion, EstadoReclamo, Excepcion, TipoExcepcion,
} from './tipos'

export const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || 'http://localhost:8000'
const SUCURSAL_ID = import.meta.env.VITE_SUCURSAL_ID as string | undefined

/** Error de la API con un mensaje listo para mostrar. */
export class ErrorApi extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

function headers(extra?: HeadersInit): Headers {
  const h = new Headers(extra)
  if (SUCURSAL_ID) h.set('X-Sucursal-Id', SUCURSAL_ID)
  return h
}

function detalleDeError(cuerpo: unknown): string | null {
  if (cuerpo && typeof cuerpo === 'object' && 'detail' in cuerpo) {
    const d = (cuerpo as { detail: unknown }).detail
    if (typeof d === 'string') return d
    if (Array.isArray(d)) return d.map((x) => x?.msg ?? String(x)).join(' · ')
  }
  return null
}

async function errorDe(resp: Response): Promise<ErrorApi> {
  let detalle: string | null = null
  try {
    detalle = detalleDeError(await resp.json())
  } catch {
    /* respuesta sin JSON */
  }
  const porDefecto: Record<number, string> = {
    400: 'Pedido inválido.',
    404: 'No se encontró lo pedido.',
    409: 'Ese mes o archivo ya estaba cargado.',
    422: 'Algún archivo no tiene el formato esperado.',
    503: 'El servidor no tiene base de datos configurada.',
  }
  return new ErrorApi(detalle ?? porDefecto[resp.status] ?? `Error del servidor (${resp.status}).`, resp.status)
}

async function pedir(ruta: string, init: RequestInit = {}): Promise<Response> {
  let resp: Response
  try {
    resp = await fetch(`${API_URL}${ruta}`, { ...init, headers: headers(init.headers) })
  } catch {
    throw new ErrorApi(`No se pudo conectar con el servidor (${API_URL}). ¿Está corriendo el backend?`, 0)
  }
  if (!resp.ok) throw await errorDe(resp)
  return resp
}

const json = async <T>(ruta: string, init?: RequestInit) => (await (await pedir(ruta, init)).json()) as T

export const api = {
  listarConciliaciones: () => json<Conciliacion[]>('/conciliaciones'),

  obtenerConciliacion: (id: string) => json<DetalleConciliacion>(`/conciliaciones/${id}`),

  listarExcepciones: (id: string, tipo?: TipoExcepcion) =>
    json<Excepcion[]>(`/conciliaciones/${id}/excepciones${tipo ? `?tipo=${encodeURIComponent(tipo)}` : ''}`),

  /** Cambia estado de reclamo y/o nota. Una nota vacía ("") la borra. */
  actualizarExcepcion: (id: string, cambio: { estado_reclamo?: EstadoReclamo; nota?: string }) =>
    json<Excepcion>(`/excepciones/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cambio),
    }),

  cambiarEstado: (id: string, estado: EstadoConciliacion) =>
    json<Conciliacion>(`/conciliaciones/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ estado }),
    }),

  async descargarExcepciones(id: string, nombre: string) {
    const blob = await (await pedir(`/conciliaciones/${id}/excepciones.xlsx`)).blob()
    const url = URL.createObjectURL(blob)
    const a = Object.assign(document.createElement('a'), { href: url, download: nombre })
    document.body.append(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  },

  /**
   * Sube los dos reportes. Usa XMLHttpRequest (no fetch) para informar el progreso de la subida.
   * La conciliación en el servidor tarda ~12 s después de subir: `onProgreso(1)` = subida terminada.
   */
  crearConciliacion(
    archivoMp: File,
    archivoBc: File,
    opciones: { reemplazar?: boolean; onProgreso?: (fraccion: number) => void } = {},
  ): Promise<Conciliacion> {
    const form = new FormData()
    form.append('archivo_mp', archivoMp)
    form.append('archivo_bc', archivoBc)
    if (opciones.reemplazar) form.append('reemplazar', 'true')

    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${API_URL}/conciliaciones`)
      headers().forEach((v, k) => xhr.setRequestHeader(k, v))
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) opciones.onProgreso?.(ev.loaded / ev.total)
      }
      xhr.upload.onload = () => opciones.onProgreso?.(1)
      xhr.onerror = () => reject(new ErrorApi(`No se pudo conectar con el servidor (${API_URL}).`, 0))
      xhr.onload = () => {
        let cuerpo: unknown = null
        try {
          cuerpo = JSON.parse(xhr.responseText)
        } catch {
          /* sin JSON */
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(cuerpo as Conciliacion)
        else
          reject(
            new ErrorApi(
              detalleDeError(cuerpo) ??
                (xhr.status === 409 ? 'Ese mes ya estaba cargado.' : `Error del servidor (${xhr.status}).`),
              xhr.status,
            ),
          )
      }
      xhr.send(form)
    })
  },
}
