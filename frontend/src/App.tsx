// Tablero con dos tabs. MP vs Reporte BC: bloques 1–7 de docs/diseno/README.md + bloque 8 (excepciones). MP vs ARCA: Arca.tsx.
import { useCallback, useEffect, useState } from 'react'
import { api, ErrorApi } from './api/client'
import type { Conciliacion, DetalleConciliacion, Usuario } from './api/tipos'
import { Alertas } from './componentes/Alertas'
import { Arca } from './componentes/Arca'
import { CargarMes } from './componentes/CargarMes'
import { Cuenta } from './componentes/Cuenta'
import { Encabezado } from './componentes/Encabezado'
import { Excepciones } from './componentes/Excepciones'
import { ExcesoPorNegocio } from './componentes/ExcesoPorNegocio'
import { GraficoMensual } from './componentes/GraficoMensual'
import { Historico } from './componentes/Historico'
import { Indicadores } from './componentes/Indicadores'
import { mesSiguiente } from './lib/formato'

const mensaje = (ex: unknown) => (ex instanceof ErrorApi ? ex.message : 'Ocurrió un error inesperado.')

const TABS = ['Reporte BC', 'ARCA'] as const

interface Props {
  usuario: Usuario
  onUsuarioCambiado: () => void
}

export default function App({ usuario, onUsuarioCambiado }: Props) {
  const puedeEditar = usuario.rol !== 'consulta' // solo para mostrar: los permisos los controla la API
  const [conciliaciones, setConciliaciones] = useState<Conciliacion[] | null>(null)
  const [seleccionadaId, setSeleccionadaId] = useState<string | null>(null)
  const [detalle, setDetalle] = useState<DetalleConciliacion | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<(typeof TABS)[number]>('Reporte BC')

  const cargarLista = useCallback(async (seleccionar?: string) => {
    try {
      const lista = await api.listarConciliaciones()
      setConciliaciones(lista)
      setError(null)
      setSeleccionadaId((actual) => seleccionar ?? (lista.some((c) => c.id === actual) ? actual : lista[0]?.id ?? null))
    } catch (ex) {
      setError(mensaje(ex))
    }
  }, [])

  useEffect(() => {
    cargarLista()
  }, [cargarLista])

  useEffect(() => {
    if (!seleccionadaId) {
      setDetalle(null)
      return
    }
    let vigente = true
    setDetalle(null)
    api.obtenerConciliacion(seleccionadaId)
      .then((d) => vigente && setDetalle(d))
      .catch((ex) => vigente && setError(mensaje(ex)))
    return () => {
      vigente = false
    }
  }, [seleccionadaId])

  const lista = conciliaciones ?? []
  const seleccionada = lista.find((c) => c.id === seleccionadaId) ?? null
  const detalleVigente = detalle && detalle.id === seleccionadaId ? detalle : null

  return (
    <div className="pagina">
      <main className="contenedor">
        <Cuenta usuario={usuario} onUsuarioCambiado={onUsuarioCambiado} />
        {/* Por ahora el tab de ARCA solo sirve para subir un archivo: sin permiso de carga no se muestra. */}
        {puedeEditar && (
          <nav className="tabs" aria-label="Conciliaciones">
            {TABS.map((t) => (
              <button key={t} type="button" className="tab" aria-current={t === tab ? 'page' : undefined} onClick={() => setTab(t)}>
                MP vs {t}
              </button>
            ))}
          </nav>
        )}
        <Encabezado contra={tab} conciliaciones={lista} seleccionada={seleccionada} onSeleccionar={setSeleccionadaId} />

        {error && (
          <div className="aviso aviso-error" role="alert">
            {error}
            <div className="aviso-acciones">
              <button type="button" className="boton boton-secundario" onClick={() => cargarLista()}>
                Reintentar
              </button>
            </div>
          </div>
        )}

        {conciliaciones === null && !error && <p className="vacio">Cargando conciliaciones…</p>}

        {/* Los dos tabs quedan montados: cambiar de uno a otro no pierde filtros, cargas ni el cruce hecho. */}
        <div className="contenedor" hidden={tab !== 'Reporte BC'}>
          {puedeEditar && (
            <CargarMes mesSiguiente={mesSiguiente(lista[0]?.periodo)} onCargado={(c) => cargarLista(c.id)} />
          )}

          {seleccionada && (
            <>
              <Indicadores conciliacion={seleccionada} />
              <div className="fila-graficos">
                <GraficoMensual conciliaciones={lista} periodoSeleccionado={seleccionada.periodo} />
                <ExcesoPorNegocio periodo={seleccionada.periodo} porNegocio={detalleVigente?.por_negocio ?? null} />
              </div>
              <Alertas alertas={detalleVigente?.alertas ?? null} />
              {/* key: al cambiar de mes se remonta y los filtros vuelven a cero */}
              <Excepciones key={seleccionada.id} conciliacion={seleccionada} puedeEditar={puedeEditar}
                onEstadoCambiado={() => cargarLista()} />
            </>
          )}

          {conciliaciones !== null && (
            <Historico conciliaciones={lista} seleccionadaId={seleccionadaId} onSeleccionar={setSeleccionadaId} />
          )}
        </div>

        {puedeEditar && (
          <div className="contenedor" hidden={tab !== 'ARCA'}>
            {seleccionada ? (
              <Arca key={seleccionada.id} conciliacion={seleccionada} />
            ) : (
              conciliaciones && <p className="vacio">Primero cargá el mes en MP vs Reporte BC.</p>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
