// Único punto de contacto con la API. Cada pedido lleva el token de la sesión; la sucursal y el rol los decide la API.
import { obtenerToken } from './sesion'
import type {
  Conciliacion, DetalleConciliacion, EstadoConciliacion, EstadoReclamo, Excepcion, ResultadoArca, Rol, TipoExcepcion,
  Usuario, UsuarioSucursal,
} from './tipos'

export const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || 'http://localhost:8000'

/** Error de la API con un mensaje listo para mostrar. */
export class ErrorApi extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

async function headers(extra?: HeadersInit): Promise<Headers> {
  const h = new Headers(extra)
  const token = await obtenerToken()
  if (token) h.set('Authorization', `Bearer ${token}`)
  return h
}

let avisarVencida: ((mensaje: string) => void) | null = null

/** Registra qué hacer cuando la API responde 401. Devuelve cómo dejar de escuchar. */
export function alVencerSesion(avisar: (mensaje: string) => void): () => void {
  avisarVencida = avisar
  return () => {
    avisarVencida = null
  }
}

function revisarSesion(error: ErrorApi): ErrorApi {
  if (error.status === 401) avisarVencida?.(error.message)
  return error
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
    401: 'Tu sesión venció. Volvé a ingresar.',
    403: 'Tu usuario no tiene permiso para hacer esto.',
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
    resp = await fetch(`${API_URL}${ruta}`, { ...init, headers: await headers(init.headers) })
  } catch {
    throw new ErrorApi(`No se pudo conectar con el servidor (${API_URL}). ¿Está corriendo el backend?`, 0)
  }
  if (!resp.ok) throw revisarSesion(await errorDe(resp))
  return resp
}

const json = async <T>(ruta: string, init?: RequestInit) => (await (await pedir(ruta, init)).json()) as T

const conCuerpo = (method: string, cuerpo: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(cuerpo),
})

async function descargar(resp: Response, nombre: string) {
  const url = URL.createObjectURL(await resp.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: nombre })
  document.body.append(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

const conArchivoArca = (archivo: File): RequestInit => {
  const body = new FormData()
  body.append('archivo_arca', archivo)
  return { method: 'POST', body }
}

export const api = {
  yo: () => json<Usuario>('/yo'),

  // Usuarios de la sucursal (solo admin)
  listarUsuarios: () => json<UsuarioSucursal[]>('/usuarios'),
  crearUsuario: (nuevo: { email: string; nombre: string; rol: Rol; password: string }) =>
    json<UsuarioSucursal>('/usuarios', conCuerpo('POST', nuevo)),
  actualizarUsuario: (id: string, cambio: { rol?: Rol; activo?: boolean }) =>
    json<UsuarioSucursal>(`/usuarios/${id}`, conCuerpo('PATCH', cambio)),
  cambiarPasswordDe: async (id: string, password: string) => {
    await pedir(`/usuarios/${id}/password`, conCuerpo('POST', { password }))
  },

  listarConciliaciones: () => json<Conciliacion[]>('/conciliaciones'),

  obtenerConciliacion: (id: string) => json<DetalleConciliacion>(`/conciliaciones/${id}`),

  listarExcepciones: (id: string, tipo?: TipoExcepcion) =>
    json<Excepcion[]>(`/conciliaciones/${id}/excepciones${tipo ? `?tipo=${encodeURIComponent(tipo)}` : ''}`),

  /** Cambia estado de reclamo y/o nota. Una nota vacía ("") la borra. */
  actualizarExcepcion: (id: string, cambio: { estado_reclamo?: EstadoReclamo; nota?: string }) =>
    json<Excepcion>(`/excepciones/${id}`, conCuerpo('PATCH', cambio)),

  cambiarEstado: (id: string, estado: EstadoConciliacion) =>
    json<Conciliacion>(`/conciliaciones/${id}`, conCuerpo('PATCH', { estado })),

  descargarExcepciones: async (id: string, nombre: string) =>
    descargar(await pedir(`/conciliaciones/${id}/excepciones.xlsx`), nombre),

  // MP vs ARCA: no guarda nada, así que el Excel vuelve a mandar el archivo.
  cruzarConArca: (id: string, archivo: File) =>
    json<ResultadoArca>(`/conciliaciones/${id}/arca`, conArchivoArca(archivo)),
  descargarCruceArca: async (id: string, archivo: File, nombre: string) =>
    descargar(await pedir(`/conciliaciones/${id}/arca/excepciones.xlsx`, conArchivoArca(archivo)), nombre),

  /**
   * Sube los dos reportes. Usa XMLHttpRequest (no fetch) para informar el progreso de la subida.
   * La conciliación en el servidor tarda ~12 s después de subir: `onProgreso(1)` = subida terminada.
   */
  async crearConciliacion(
    archivoMp: File,
    archivoBc: File,
    opciones: { reemplazar?: boolean; onProgreso?: (fraccion: number) => void } = {},
  ): Promise<Conciliacion> {
    const form = new FormData()
    form.append('archivo_mp', archivoMp)
    form.append('archivo_bc', archivoBc)
    if (opciones.reemplazar) form.append('reemplazar', 'true')

    const cabeceras = await headers()
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${API_URL}/conciliaciones`)
      cabeceras.forEach((v, k) => xhr.setRequestHeader(k, v))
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
            revisarSesion(new ErrorApi(
              detalleDeError(cuerpo) ??
                (xhr.status === 409 ? 'Ese mes ya estaba cargado.' : `Error del servidor (${xhr.status}).`),
              xhr.status,
            )),
          )
      }
      xhr.send(form)
    })
  },
}
