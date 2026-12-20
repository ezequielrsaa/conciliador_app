// Bloque 3: cuatro tarjetas con los números del mes seleccionado.
import { useEffect, useId, useState, type ReactNode } from 'react'
import { api } from '../api/client'
import type { Conciliacion } from '../api/tipos'
import { num, pesos, pesosM, plural, porcentaje } from '../lib/formato'
import { faltantesPorSede, type FaltantesSede } from '../lib/sedes'

interface Props {
  conciliacion: Conciliacion
}

export function Indicador({ titulo, valor, detalle, color }: { titulo: string; valor: string; detalle: ReactNode; color?: 'naranja' | 'azul' }) {
  return (
    <div className="tarjeta indicador">
      <span className="secundario">{titulo}</span>
      <span className={`kpi${color ? ` kpi-${color}` : ''}`}>{valor}</span>
      <span className="secundario">{detalle}</span>
    </div>
  )
}

/** "En N sedes" con el detalle por sede al pasar el mouse (o al enfocarlo con el teclado). */
function VariasSedes({ sedes }: { sedes: FaltantesSede[] }) {
  const id = useId()
  return (
    <span className="con-ayuda" tabIndex={0} aria-describedby={id}>
      En {num(sedes.length)} sedes
      <span className="ayuda" role="tooltip" id={id}>
        {sedes.map((s) => (
          <span className="ayuda-fila" key={s.sede}>
            <span>{s.sede} · {plural(s.cantidad, 'cobro', 'cobros')}</span>
            <strong>{pesos(s.monto)}</strong>
          </span>
        ))}
      </span>
    </span>
  )
}

/** Faltantes "Falta en BC" agrupados por sede (negocio_vendedor). null = cargando o sin datos. */
function useFaltantesPorSede(c: Conciliacion) {
  const [sedes, setSedes] = useState<FaltantesSede[] | null>(null)
  useEffect(() => {
    setSedes(null)
    if (c.cant_falta_en_bc === 0) return
    let vigente = true
    api.listarExcepciones(c.id, 'Falta en BC')
      .then((exc) => vigente && setSedes(faltantesPorSede(exc)))
      .catch(() => vigente && setSedes(null)) // la tarjeta muestra un texto genérico
    return () => {
      vigente = false
    }
  }, [c.id, c.cant_falta_en_bc])
  return sedes
}

function detalleFaltantes(c: Conciliacion, sedes: FaltantesSede[] | null): ReactNode {
  if (c.cant_falta_en_bc === 0) return 'Todos los cobros de MP figuran en el BC'
  if (sedes?.length === 1) return `Todos de ${sedes[0].sede}`
  if (sedes && sedes.length > 1) return <VariasSedes sedes={sedes} />
  return 'Cobros de MP que el sistema no informó'
}

export function Indicadores({ conciliacion: c }: Props) {
  const sedes = useFaltantesPorSede(c)
  const conciliados = c.mp_cantidad > 0 ? c.cant_ok / c.mp_cantidad : 0
  return (
    <section className="indicadores" aria-label="Indicadores del mes">
      <Indicador
        titulo="Cobros conciliados"
        valor={porcentaje(conciliados)}
        detalle={`${num(c.cant_ok)} de ${num(c.mp_cantidad)} cobros de MP`}
      />
      <Indicador
        titulo="Monto conciliado"
        valor={pesosM(c.monto_conciliado)}
        detalle="Monto recibido que coincide en MP y BC"
      />
      <Indicador
        titulo="Faltan en Reporte BC"
        valor={c.cant_falta_en_bc === 0 ? '0' : `${num(c.cant_falta_en_bc)} · ${pesos(c.falta_en_bc_monto)}`}
        detalle={detalleFaltantes(c, sedes)}
        color={c.cant_falta_en_bc > 0 ? 'naranja' : undefined}
      />
      <Indicador
        titulo="Exceso de comisión de cadena"
        valor={pesos(c.exceso_comision)}
        detalle={
          c.cant_alerta_comision === 0
            ? 'Ningún cobro con comisión mayor al precio'
            : `${plural(c.cant_alerta_comision, 'cobro', 'cobros')} con comisión mayor al precio`
        }
        color="azul"
      />
    </section>
  )
}
