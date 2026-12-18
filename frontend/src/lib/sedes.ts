// Faltantes (Falta en BC / Falta en archivo MP) se muestran por SEDE = negocio_vendedor (la que vendió y cobró);
// si viene vacío, se usa negocio. El exceso de comisión, en cambio, va por Negocio (resumen_negocio).
// Decisión en CLAUDE.md ("Por qué negocio se muestra cada cosa").
// SOLO para la interfaz (tarjeta de faltantes y vista de excepciones). Las alertas se calculan en el backend
// con la misma regla en Python: backend/app/conciliacion/sedes.py. Si la regla cambia, cambiarla en los dos.
import type { Excepcion } from '../api/tipos'

export interface FaltantesSede {
  sede: string
  cantidad: number
  monto: number // precio final
}

export const sedeDe = (e: Pick<Excepcion, 'negocio_vendedor' | 'negocio'>) =>
  e.negocio_vendedor?.trim() || e.negocio?.trim() || 'Sin sede'

/** Agrupa excepciones por sede, de mayor a menor monto. */
export function faltantesPorSede(excepciones: Excepcion[]): FaltantesSede[] {
  const grupos = new Map<string, FaltantesSede>()
  for (const e of excepciones) {
    const sede = sedeDe(e)
    const g = grupos.get(sede) ?? { sede, cantidad: 0, monto: 0 }
    g.cantidad += 1
    g.monto += Number(e.precio_final) || 0
    grupos.set(sede, g)
  }
  return [...grupos.values()].sort((a, b) => b.monto - a.monto || a.sede.localeCompare(b.sede, 'es'))
}
