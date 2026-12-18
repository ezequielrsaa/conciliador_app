// Bloque 6: alertas automáticas del mes (las genera el backend; reglas en docs/modelo-datos.md, etapa 5).
import type { Alerta } from '../api/tipos'

function IconoAdvertencia() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#B35400" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l10 18H2L12 3z" />
      <path d="M12 10v5M12 18h.01" />
    </svg>
  )
}

/** Título en negrita para alertas que no son de un negocio (reglas en backend/app/alertas.py). */
const TITULO_POR_REGLA: Record<string, string> = {
  volumen_atipico: 'Cobros de MP',
  faltantes_fuera_de_rango: 'Faltantes del mes',
}

export function Alertas({ alertas }: { alertas: Alerta[] | null }) {
  return (
    <section className="tarjeta alertas">
      <h2>Alertas automáticas</h2>
      {alertas === null ? (
        <p className="vacio">Cargando…</p>
      ) : alertas.length === 0 ? (
        <p className="vacio">No hay alertas automáticas para este mes.</p>
      ) : (
        alertas.map((a) => {
          const titulo = a.negocio ?? TITULO_POR_REGLA[a.regla]
          return (
            <div className="alerta" key={a.id}>
              <IconoAdvertencia />
              <p>
                {titulo && <strong>{titulo}: </strong>}
                {a.mensaje}
              </p>
            </div>
          )
        })
      )}
    </section>
  )
}
