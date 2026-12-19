// Sesión del usuario (Supabase Auth). Supabase se usa SOLO para esto: los datos salen siempre de la API.
import { createClient, isAuthRetryableFetchError, type AuthError } from '@supabase/supabase-js'

const URL_SUPABASE = import.meta.env.VITE_SUPABASE_URL as string | undefined
const CLAVE_PUBLICA = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined

const auth = URL_SUPABASE && CLAVE_PUBLICA ? createClient(URL_SUPABASE, CLAVE_PUBLICA).auth : null

/** false si falta completar frontend/.env.local */
export const hayConfiguracion = auth !== null

const MENSAJES: Record<string, string> = {
  invalid_credentials: 'El email o la contraseña no son correctos.',
  over_request_rate_limit: 'Demasiados intentos seguidos. Esperá unos minutos y probá de nuevo.',
  same_password: 'La contraseña nueva tiene que ser distinta de la actual.',
  weak_password: 'La contraseña es demasiado débil: probá con una más larga.',
}

function errorDe(error: AuthError): Error {
  if (isAuthRetryableFetchError(error)) return new Error('No se pudo conectar. Revisá tu conexión a internet.')
  return new Error(MENSAJES[error.code ?? ''] ?? 'No se pudo completar. Probá de nuevo.')
}

/** Token vigente para la API (lo renueva si venció), o null si no hay sesión. */
export async function obtenerToken(): Promise<string | null> {
  return (await auth?.getSession())?.data.session?.access_token ?? null
}

/** Avisa el id del usuario logueado (null = sin sesión), ahora y en cada cambio. Devuelve cómo dejar de escuchar. */
export function escucharSesion(avisar: (usuarioId: string | null) => void): () => void {
  if (!auth) {
    avisar(null)
    return () => {}
  }
  const { data } = auth.onAuthStateChange((_evento, sesion) => avisar(sesion?.user.id ?? null))
  return () => data.subscription.unsubscribe()
}

export async function ingresar(email: string, password: string): Promise<void> {
  const { error } = await auth!.signInWithPassword({ email: email.trim(), password })
  if (error) throw errorDe(error)
}

/** Cierra la sesión en este navegador (no en otros dispositivos). */
export async function salir(): Promise<void> {
  await auth?.signOut({ scope: 'local' })
}

/** Pide la contraseña actual para que nadie la cambie desde una sesión que quedó abierta. */
export async function cambiarPassword(email: string, actual: string, nueva: string): Promise<void> {
  const ingreso = await auth!.signInWithPassword({ email, password: actual })
  if (ingreso.error) {
    throw ingreso.error.code === 'invalid_credentials'
      ? new Error('La contraseña actual no es correcta.')
      : errorDe(ingreso.error)
  }
  const { error } = await auth!.updateUser({ password: nueva })
  if (error) throw errorDe(error)
}
