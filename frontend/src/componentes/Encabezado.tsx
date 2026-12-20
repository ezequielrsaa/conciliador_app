// Bloque 1: etiqueta, título, mes seleccionado, selector de mes y descarga de excepciones.
import { useState } from 'react'
import { api, ErrorApi } from '../api/client'
import type { Conciliacion } from '../api/tipos'
import { mesLargo, mesTitulo } from '../lib/formato'

interface Props {
  contra: 'Reporte BC' | 'ARCA'
  conciliaciones: Conciliacion[]
  seleccionada: Conciliacion | null
  onSeleccionar: (id: string) => void
}

export function Encabezado({ contra, conciliaciones, seleccionada, onSeleccionar }: Props) {
  const [descargando, setDescargando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function descargar() {
    if (!seleccionada) return
    setDescargando(true)
    setError(null)
    try {
      await api.descargarExcepciones(seleccionada.id, `excepciones_${seleccionada.periodo.slice(0, 7)}.xlsx`)
    } catch (ex) {
      setError(ex instanceof ErrorApi ? ex.message : 'No se pudo descargar el Excel.')
    } finally {
      setDescargando(false)
    }
  }

  return (
    <header className="encabezado">
      <div className="encabezado-textos">
        <span className="etiqueta">SPORT CLUB · COBRANZA</span>
        <h1>Conciliación Mercado Pago vs {contra}</h1>
        <span style={{ fontSize: 14, color: 'var(--texto-2)' }}>
          {seleccionada
            ? `Mes seleccionado: ${mesLargo(seleccionada.periodo)} · ${seleccionada.archivo_mp_nombre}`
            : 'Todavía no hay meses cargados'}
        </span>
        {error && <span style={{ fontSize: 13, color: 'var(--naranja-texto)' }}>{error}</span>}
      </div>
      {conciliaciones.length > 0 && (
        <div className="acciones">
          <select
            className="selector"
            value={seleccionada?.id ?? ''}
            onChange={(e) => onSeleccionar(e.target.value)}
            aria-label="Mes seleccionado"
          >
            {conciliaciones.map((c) => (
              <option key={c.id} value={c.id}>
                {mesTitulo(c.periodo)}
              </option>
            ))}
          </select>
          {contra === 'Reporte BC' && (
            <button type="button" className="boton boton-primario" onClick={descargar} disabled={!seleccionada || descargando}>
              {descargando ? 'Descargando…' : 'Descargar excepciones (.xlsx)'}
            </button>
          )}
        </div>
      )}
    </header>
  )
}
