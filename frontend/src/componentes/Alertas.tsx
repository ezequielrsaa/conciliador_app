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

export function Alertas({ alertas }: { alertas: Alerta[] | null }) {
  return (
    <section className="tarjeta alertas">
      <h2>Alertas automáticas</h2>
      {alertas === null ? (
        <p className="vacio">Cargando…</p>
      ) : alertas.length === 0 ? (
        <p className="vacio">No hay alertas automáticas para este mes.</p>
      ) : (
        alertas.map((a) => (
          <div className="alerta" key={a.id}>
            <IconoAdvertencia />
            <p>
              {a.negocio && <strong>{a.negocio}: </strong>}
              {a.mensaje}
            </p>
          </div>
        ))
      )}
    </section>
  )
}
