// Bloque 5: exceso de comisión por negocio del mes seleccionado (barras horizontales, sin librería).
import type { ResumenNegocio } from '../api/tipos'
import { MESES_CORTOS, partesPeriodo, pesos, plural } from '../lib/formato'

interface Props {
  periodo: string
  porNegocio: ResumenNegocio[] | null
}

/** "SportClub Chango Más Talleres" → "Chango Más Talleres" (como en la maqueta). */
const nombreCorto = (negocio: string) => negocio.replace(/^sport\s*club\s+/i, '').trim() || negocio

export function ExcesoPorNegocio({ periodo, porNegocio }: Props) {
  const filas = (porNegocio ?? [])
    .filter((n) => n.alerta_comision_monto > 0)
    .sort((a, b) => b.alerta_comision_monto - a.alerta_comision_monto)
  const maximo = filas[0]?.alerta_comision_monto ?? 0
  const mes = MESES_CORTOS[partesPeriodo(periodo).mes - 1].toLowerCase()

  return (
    <section className="tarjeta por-negocio">
      <h2>Exceso de comisión por negocio · {mes}</h2>
      {porNegocio === null ? (
        <p className="vacio">Cargando…</p>
      ) : filas.length === 0 ? (
        <p className="vacio">Ningún negocio con exceso de comisión este mes.</p>
      ) : (
        filas.map((n) => (
          <div className="barra-negocio" key={n.negocio}>
            <div className="barra-negocio-textos">
              <span title={n.negocio}>
                {nombreCorto(n.negocio)}{' '}
                <span style={{ color: 'var(--texto-2)', whiteSpace: 'nowrap' }}>
                  · {plural(n.alerta_comision_cantidad, 'cobro', 'cobros')}
                </span>
              </span>
              <span style={{ fontWeight: 600 }}>{pesos(n.alerta_comision_monto)}</span>
            </div>
            <div className="barra-pista">
              <div style={{ width: `${(n.alerta_comision_monto / maximo) * 100}%` }} />
            </div>
          </div>
        ))
      )}
    </section>
  )
}
