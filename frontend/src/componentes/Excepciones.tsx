// Bloque 8 (no está en la maqueta): excepciones del mes seleccionado, con filtros, estado de reclamo y notas,
// más el estado del mes. Faltantes se agrupan por SEDE (negocio_vendedor → negocio); el resto, por negocio.
import { useEffect, useMemo, useState } from 'react'
import { api, ErrorApi } from '../api/client'
import type { Auditoria, Conciliacion, EstadoConciliacion, EstadoReclamo, Excepcion, TipoExcepcion } from '../api/tipos'
import { fechaHora, mesLargo, nombreMes, num, pesos, sinPrefijo } from '../lib/formato'
import { sedeDe } from '../lib/sedes'
import { Chip } from './Chip'

const TIPOS: { tipo: TipoExcepcion; corto: string }[] = [
  { tipo: 'Falta en BC', corto: 'Faltan en BC' },
  { tipo: 'Falta en archivo MP', corto: 'Faltan en MP' },
  { tipo: 'Diferencia de importe', corto: 'Diferencias' },
  { tipo: 'Comisión cadena > Precio final', corto: 'Comisión' },
]
const CORTO = Object.fromEntries(TIPOS.map((t) => [t.tipo, t.corto])) as Record<TipoExcepcion, string>
const ORDEN = Object.fromEntries(TIPOS.map((t, i) => [t.tipo, i])) as Record<TipoExcepcion, number>
const ESTADOS_RECLAMO: EstadoReclamo[] = ['Pendiente', 'Reclamado', 'Resuelto', 'Descartado']
const ESTADOS_MES: EstadoConciliacion[] = ['Revisar', 'Reclamado', 'Conciliado']

const esFaltante = (t: TipoExcepcion) => t === 'Falta en BC' || t === 'Falta en archivo MP'

/** Sede para faltantes (regla de sedes.ts); negocio para comisión y diferencias. */
const grupoDe = (e: Excepcion) => (esFaltante(e.tipo) ? sedeDe(e) : e.negocio?.trim() || 'Sin negocio')

const importeDe = (e: Excepcion) =>
  e.tipo === 'Comisión cadena > Precio final' ? Number(e.exceso_comision) || 0 : Number(e.precio_final) || 0

const mensaje = (ex: unknown) => (ex instanceof ErrorApi ? ex.message : 'No se pudo guardar.')

/** "Ana · 19/12/26, 14:30": último cambio, o null si no hubo. */
const autoria = (a: Auditoria) =>
  a.actualizado_en && [a.actualizado_por_nombre, fechaHora(a.actualizado_en)].filter(Boolean).join(' · ')

interface Props {
  conciliacion: Conciliacion
  puedeEditar: boolean
  onEstadoCambiado: () => void
}

export function Excepciones({ conciliacion: c, puedeEditar, onEstadoCambiado }: Props) {
  const [filas, setFilas] = useState<Excepcion[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tipo, setTipo] = useState<TipoExcepcion | null>(null)
  const [grupo, setGrupo] = useState('')
  const [estado, setEstado] = useState<EstadoReclamo | ''>('')

  useEffect(() => {
    let vigente = true
    api.listarExcepciones(c.id)
      .then((x) => vigente && setFilas(x))
      .catch((ex) => vigente && setError(mensaje(ex)))
    return () => {
      vigente = false
    }
  }, [c.id])

  const ordenadas = useMemo(
    () =>
      [...(filas ?? [])].sort(
        (a, b) =>
          ORDEN[a.tipo] - ORDEN[b.tipo] ||
          grupoDe(a).localeCompare(grupoDe(b), 'es') ||
          importeDe(b) - importeDe(a),
      ),
    [filas],
  )
  const conteo = (t: TipoExcepcion) => ordenadas.filter((e) => e.tipo === t).length
  const grupos = useMemo(
    () => [...new Set(ordenadas.filter((e) => !tipo || e.tipo === tipo).map(grupoDe))].sort((a, b) => a.localeCompare(b, 'es')),
    [ordenadas, tipo],
  )
  const visibles = ordenadas.filter(
    (e) => (!tipo || e.tipo === tipo) && (!grupo || grupoDe(e) === grupo) && (!estado || e.estado_reclamo === estado),
  )
  const hayFiltros = tipo !== null || grupo !== '' || estado !== ''

  function reemplazar(nueva: Excepcion) {
    setFilas((xs) => xs?.map((x) => (x.id === nueva.id ? nueva : x)) ?? xs)
  }

  return (
    <section className="tarjeta" aria-labelledby="titulo-excepciones">
      <div className="tarjeta-titulo">
        <h2 id="titulo-excepciones">Excepciones de {mesLargo(c.periodo)}</h2>
        {puedeEditar ? (
          <EstadoDelMes conciliacion={c} onCambiado={onEstadoCambiado} />
        ) : (
          <div className="estado-mes">
            <Chip estado={c.estado} />
            {autoria(c) && <span className="secundario">{autoria(c)}</span>}
          </div>
        )}
      </div>

      {error ? (
        <p className="aviso aviso-error" role="alert">{error}</p>
      ) : filas === null ? (
        <p className="vacio">Cargando excepciones…</p>
      ) : filas.length === 0 ? (
        <p className="vacio">Este mes no tiene excepciones.</p>
      ) : (
        <>
          <div className="filtros">
            <div className="chips-tipo" role="group" aria-label="Tipo de excepción">
              <button type="button" className="chip-filtro" aria-pressed={tipo === null}
                onClick={() => { setTipo(null); setGrupo('') }}>
                Todas <span>{num(ordenadas.length)}</span>
              </button>
              {TIPOS.filter((t) => conteo(t.tipo) > 0).map((t) => (
                <button key={t.tipo} type="button" className="chip-filtro" aria-pressed={tipo === t.tipo}
                  title={t.tipo} onClick={() => { setTipo(t.tipo); setGrupo('') }}>
                  {t.corto} <span>{num(conteo(t.tipo))}</span>
                </button>
              ))}
            </div>
            <select className="selector selector-chico" value={grupo} onChange={(e) => setGrupo(e.target.value)}
              aria-label="Sede o negocio">
              <option value="">Todas las sedes y negocios</option>
              {grupos.map((g) => <option key={g} value={g}>{sinPrefijo(g)}</option>)}
            </select>
            <select className="selector selector-chico" value={estado}
              onChange={(e) => setEstado(e.target.value as EstadoReclamo | '')} aria-label="Filtrar por estado de reclamo">
              <option value="">Todos los reclamos</option>
              {ESTADOS_RECLAMO.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <span className="secundario">
              Mostrando {num(visibles.length)} de {num(ordenadas.length)}
              {hayFiltros && (
                <>
                  {' · '}
                  <button type="button" className="enlace"
                    onClick={() => { setTipo(null); setGrupo(''); setEstado('') }}>
                    Limpiar filtros
                  </button>
                </>
              )}
            </span>
          </div>

          {visibles.length === 0 ? (
            <p className="vacio">Ninguna excepción con estos filtros.</p>
          ) : (
            <div className="tabla-scroll">
              <table className="t t-excepciones">
                <thead>
                  <tr>
                    <th scope="col">Tipo</th>
                    <th scope="col">Sede / negocio</th>
                    <th scope="col">Boleta / ID de pago</th>
                    <th scope="col">DNI</th>
                    <th scope="col">Plan</th>
                    <th scope="col">Aprobación</th>
                    <th scope="col" className="num">Importe</th>
                    <th scope="col">Reclamo</th>
                    <th scope="col">Nota</th>
                  </tr>
                </thead>
                <tbody>
                  {visibles.map((e) => (
                    <Fila key={e.id} excepcion={e} puedeEditar={puedeEditar} onActualizada={reemplazar} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function EstadoDelMes({ conciliacion: c, onCambiado }: { conciliacion: Conciliacion; onCambiado: () => void }) {
  const [valor, setValor] = useState(c.estado)
  const [guardando, setGuardando] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setValor(c.estado), [c.estado])

  async function cambiar(nuevo: EstadoConciliacion) {
    const anterior = valor
    setValor(nuevo)
    setGuardando(true)
    setError(null)
    try {
      await api.cambiarEstado(c.id, nuevo)
      onCambiado()
    } catch (ex) {
      setValor(anterior)
      setError(mensaje(ex))
    } finally {
      setGuardando(false)
    }
  }

  // Acción (no filtro): tres botones con el estado actual resaltado con los colores del chip del histórico.
  const texto = `Marcar ${nombreMes(c.periodo)} como:`
  return (
    <div className="estado-mes" role="group" aria-label={texto}>
      <span className="secundario">{texto}</span>
      {ESTADOS_MES.map((s) => (
        <button
          key={s}
          type="button"
          className={`boton-estado${s === valor ? ` chip-${s}` : ''}`}
          aria-pressed={s === valor}
          disabled={guardando}
          onClick={() => s !== valor && cambiar(s)}
        >
          {s}
        </button>
      ))}
      {guardando ? (
        <span className="secundario">Guardando…</span>
      ) : (
        autoria(c) && <span className="secundario" title="Último cambio de estado">{autoria(c)}</span>
      )}
      {error && <span className="texto-error">{error}</span>}
    </div>
  )
}

type Guardado = 'nada' | 'guardando' | 'ok' | 'error'

function Fila({ excepcion: e, puedeEditar, onActualizada }: {
  excepcion: Excepcion
  puedeEditar: boolean
  onActualizada: (x: Excepcion) => void
}) {
  const [nota, setNota] = useState(e.nota ?? '')
  const [estadoGuardado, setEstadoGuardado] = useState<Guardado>('nada')
  const [error, setError] = useState<string | null>(null)

  async function guardar(cambio: { estado_reclamo?: EstadoReclamo; nota?: string }) {
    setEstadoGuardado('guardando')
    setError(null)
    if (cambio.estado_reclamo) onActualizada({ ...e, estado_reclamo: cambio.estado_reclamo }) // optimista
    try {
      onActualizada(await api.actualizarExcepcion(e.id, cambio))
      setEstadoGuardado('ok')
    } catch (ex) {
      onActualizada(e) // vuelve atrás (la nota escrita queda en el campo para reintentar)
      setError(mensaje(ex))
      setEstadoGuardado('error')
    }
  }

  function guardarNota() {
    const limpia = nota.trim()
    if (limpia !== (e.nota ?? '')) guardar({ nota: limpia })
  }

  const dif = e.tipo === 'Diferencia de importe' && e.dif_monto_recibido != null ? Number(e.dif_monto_recibido) : null

  return (
    <tr>
      <td>{CORTO[e.tipo]}</td>
      <td title={grupoDe(e)}>{sinPrefijo(grupoDe(e))}</td>
      <td className="mono">
        {e.id_boleta}
        <div className="secundario">{e.id_pago ?? 'sin ID de pago'}</div>
      </td>
      <td className="mono">{e.dni ?? '—'}</td>
      <td className="celda-larga" title={e.plan ?? undefined}>{e.plan ?? '—'}</td>
      <td>{e.fecha_aprobacion ?? '—'}</td>
      <td className="num">
        {pesos(importeDe(e))}
        {dif !== null && <div className="secundario">dif. recibido {pesos(dif)}</div>}
      </td>
      <td>
        {puedeEditar ? (
          <select className="selector selector-chico" value={e.estado_reclamo}
            aria-label={`Estado de reclamo de la boleta ${e.id_boleta}`}
            onChange={(ev) => guardar({ estado_reclamo: ev.target.value as EstadoReclamo })}>
            {ESTADOS_RECLAMO.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        ) : (
          e.estado_reclamo
        )}
      </td>
      <td>
        <div className="nota">
          {puedeEditar ? (
            <input
              type="text"
              className="campo-nota"
              value={nota}
              placeholder="Agregá una nota"
              maxLength={500}
              aria-label={`Nota de la boleta ${e.id_boleta}`}
              onChange={(ev) => { setNota(ev.target.value); setEstadoGuardado('nada') }}
              onBlur={guardarNota}
              onKeyDown={(ev) => { if (ev.key === 'Enter') ev.currentTarget.blur() }}
            />
          ) : (
            <span className="nota-texto">{e.nota || '—'}</span>
          )}
          {autoria(e) && <span className="guardado" title="Último cambio">{autoria(e)}</span>}
          {estadoGuardado !== 'nada' && (
            <span className={`guardado guardado-${estadoGuardado}`} aria-live="polite" title={error ?? undefined}>
              {estadoGuardado === 'guardando' ? 'Guardando…' : estadoGuardado === 'ok' ? 'Guardado' : 'No se guardó'}
            </span>
          )}
        </div>
      </td>
    </tr>
  )
}
