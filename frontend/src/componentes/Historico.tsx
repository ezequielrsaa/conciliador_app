// Bloque 7: histórico de conciliaciones, más nuevo arriba. Clic en una fila = seleccionar el mes.
import type { Conciliacion } from '../api/tipos'
import { mesCorto, num, pesos } from '../lib/formato'
import { Chip } from './Chip'

interface Props {
  conciliaciones: Conciliacion[]
  seleccionadaId: string | null
  onSeleccionar: (id: string) => void
}

const cantidadYMonto = (cant: number, monto: number) => (cant === 0 ? '0' : `${num(cant)} · ${pesos(monto)}`)

export function Historico({ conciliaciones, seleccionadaId, onSeleccionar }: Props) {
  return (
    <section className="tarjeta">
      <h2>Histórico de conciliaciones</h2>
      {conciliaciones.length === 0 ? (
        <p className="vacio">Todavía no hay meses cargados. Cargá el primero arriba.</p>
      ) : (
        <div className="tabla-scroll">
          <table className="t">
            <thead>
              <tr>
                <th scope="col" style={{ width: '12%' }}>Mes</th>
                <th scope="col" className="num" style={{ width: '12%' }}>Cobros MP</th>
                <th scope="col" className="num" style={{ width: '12%' }}>Conciliados</th>
                <th scope="col" className="num" style={{ width: '17%' }}>Faltan en BC</th>
                <th scope="col" className="num" style={{ width: '12%' }}>Faltan en MP</th>
                <th scope="col" className="num" style={{ width: '20%' }}>Alertas comisión</th>
                <th scope="col" style={{ width: '15%' }}>Estado</th>
              </tr>
            </thead>
            <tbody>
              {conciliaciones.map((c) => (
                <tr
                  key={c.id}
                  className={c.id === seleccionadaId ? 'seleccionada' : undefined}
                  onClick={() => onSeleccionar(c.id)}
                  aria-selected={c.id === seleccionadaId}
                >
                  <th scope="row">
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); onSeleccionar(c.id) }}
                      style={{ all: 'unset', cursor: 'pointer' }}
                    >
                      {mesCorto(c.periodo)}
                    </button>
                  </th>
                  <td className="num">{num(c.mp_cantidad)}</td>
                  <td className="num">{num(c.cant_ok)}</td>
                  <td className="num">{cantidadYMonto(c.cant_falta_en_bc, c.falta_en_bc_monto)}</td>
                  <td className="num">{cantidadYMonto(c.cant_falta_en_mp, c.falta_en_mp_monto)}</td>
                  <td className="num">{cantidadYMonto(c.cant_alerta_comision, c.exceso_comision)}</td>
                  <td><Chip estado={c.estado} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
