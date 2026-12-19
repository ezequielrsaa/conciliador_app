import type { Rol } from '../api/tipos'

/** Nombre y alcance de cada rol. Solo para mostrar: los permisos los controla la API. */
export const ROLES: Record<Rol, { nombre: string; detalle: string }> = {
  admin: { nombre: 'Administración', detalle: 'todo, más los usuarios de la sucursal' },
  carga: { nombre: 'Carga', detalle: 'sube reportes, cambia estados y notas' },
  consulta: { nombre: 'Consulta', detalle: 'mira y descarga, no modifica' },
}

/** Igual que PASSWORD_MINIMO en backend/app/servicios.py */
export const PASSWORD_MINIMO = 8
