// Tab "MP vs ARCA": cruza un mes ya cargado contra Mis Comprobantes. Por ahora no se guarda (docs/conciliacion-arca.md).
import { useState } from 'react'
import { api, ErrorApi } from '../api/client'
import type { Conciliacion, EstadoArca, ResultadoArca } from '../api/tipos'
import { mesLargo, num, pesos, pesosM, plural, porcentaje, sinPrefijo } from '../lib/formato'
import { esXlsx, ZonaArchivo } from './CargarMes'
import { Indicador } from './Indicadores'

const FILAS_POR_ESTADO = 200 // igual que en backend/app/main.py

/** Orden y nombre corto de los filtros. Los dos estados sin detalle (normales) no van. */
const FILTROS: [EstadoArca, string][] = [
  ['Cobro sin factura', 'Cobros sin factura'],
  ['Factura sin explicar', 'Facturas sin explicar'],
  ['Diferencia de importe', 'Diferencias'],
  ['Facturado con demora', 'Con demora'],
  ['Emparejado por importe', 'Por importe'],
  ['Pendiente de factura', 'Pendientes'],
  ['Factura en efectivo', 'En efectivo'],
  ['Factura de posible mes anterior', 'Posible mes anterior'],
  ['Comprobante a revisar', 'A revisar a mano'],
  ['Nota de crédito', 'Notas de crédito'],
  ['Factura anulada', 'Anuladas'],
]

/** "2026-12-05" → "05/12/2026" */
const fecha = (iso: string) => iso.split('-').reverse().join('/')

export function Arca({ conciliacion: c }: { conciliacion: Conciliacion }) {
  const [archivo, setArchivo] = useState<File | null>(null)
  const [resultado, setResultado] = useState<{ r: ResultadoArca; archivo: File } | null>(null)
  const [ocupado, setOcupado] = useState<'cruzando' | 'descargando' | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function hacer(que: 'cruzando' | 'descargando', accion: () => Promise<void>) {
    setOcupado(que)
    setError(null)
    try {
      await accion()
    } catch (ex) {
      setError(ex instanceof ErrorApi ? ex.message : 'Ocurrió un error inesperado.')
    } finally {
      setOcupado(null)
    }
  }

  function recibir(lista: FileList | null) {
    const f = lista?.[0]
    if (!f) return
    setError(esXlsx(f) ? null : `"${f.name}" no es un archivo .xlsx.`)
    if (esXlsx(f)) setArchivo(f)
  }

  const cruzar = (f: File) => hacer('cruzando', async () => {
    setResultado(null)
    setResultado({ r: await api.cruzarConArca(c.id, f), archivo: f })
  })

  return (
    <>
      <section className="tarjeta" style={{ gap: 16 }}>
        <div className="tarjeta-titulo">
          <h2>Facturas de {mesLargo(c.periodo)}</h2>
          <span className="secundario">Los cobros de MP y del Reporte BC ya están cargados</span>
        </div>
        <div className="carga">
          <ZonaArchivo titulo="MIS COMPROBANTES EMITIDOS" ayuda="Arrastrá el .xlsx de ARCA, desde el día 1 hasta el 5 del mes siguiente"
            archivo={archivo} ocupado={ocupado !== null} onArchivos={recibir} />
          <button type="button" className="boton boton-negro" style={{ flex: '0 0 auto' }}
            disabled={!archivo || ocupado !== null} onClick={() => archivo && cruzar(archivo)}>
            {ocupado === 'cruzando' ? 'Cruzando…' : 'Cruzar con facturas'}
          </button>
        </div>
        {ocupado === 'cruzando' && (
          <div role="status" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <span className="secundario">Buscando la factura de cada cobro… puede tardar unos 20 segundos.</span>
            <div className="progreso progreso-indeterminado"><div /></div>
          </div>
        )}
        {error && <p className="aviso aviso-error" role="alert">{error}</p>}
        <span className="secundario">
          En prueba: el resultado no se guarda. Si cambiás de mes o cerrás la página, hay que volver a cruzar.
        </span>
      </section>

      {resultado && (
        <Resultado key={resultado.archivo.name + resultado.archivo.lastModified} r={resultado.r}
          descargando={ocupado === 'descargando'} ocupado={ocupado !== null}
          onDescargar={() => hacer('descargando', () =>
            api.descargarCruceArca(c.id, resultado.archivo, `mp_vs_arca_${resultado.r.periodo}.xlsx`))} />
      )}
    </>
  )
}

function Resultado({ r, ocupado, descargando, onDescargar }: {
  r: ResultadoArca
  ocupado: boolean
  descargando: boolean
  onDescargar: () => void
}) {
  const [elegido, setElegido] = useState<EstadoArca | null>(null)
  const e = r.estados
  const filtros = FILTROS.filter(([s]) => e[s].cantidad > 0)
  const estado = elegido ?? filtros[0]?.[0]
  const filas = r.detalle.filter((d) => d.estado === estado)

  const conFactura = e['Con factura'].cantidad + e['Facturado con demora'].cantidad
    + e['Emparejado por importe'].cantidad + e['Diferencia de importe'].cantidad
  const sinFactura = e['Cobro sin factura']
  const pendientes = e['Pendiente de factura'].cantidad
  const efectivo = e['Factura en efectivo']
  const otros = e['Factura de otro cobro de MP']
  const sinExplicar = e['Factura sin explicar']
  const cantidadYMonto = (x: { cantidad: number; monto: number }) =>
    x.cantidad === 0 ? '0' : `${num(x.cantidad)} · ${pesos(x.monto)}`

  return (
    <>
      <section className="indicadores" aria-label="Resultado del cruce">
        <Indicador titulo="Cobros con factura" valor={porcentaje(r.cobros_cantidad ? conFactura / r.cobros_cantidad : 0)}
          detalle={`${num(conFactura)} de ${num(r.cobros_cantidad)} cobros de MP`} />
        <Indicador titulo="Cobros sin factura" valor={cantidadYMonto(sinFactura)}
          color={sinFactura.cantidad > 0 ? 'naranja' : undefined}
          detalle={pendientes > 0 ? `Y ${plural(pendientes, 'pendiente', 'pendientes')}: todavía en plazo`
            : sinFactura.cantidad > 0 ? 'Ingresos que no aparecen facturados' : 'Todos los cobros de MP tienen factura'} />
        <Indicador titulo="Facturas en efectivo" valor={efectivo.cantidad === 0 ? '0' : `${num(efectivo.cantidad)} · ${pesosM(efectivo.monto)}`}
          detalle={`Figuran como efectivo en el Reporte BC${
            otros.cantidad > 0 ? `. Otras ${num(otros.cantidad)} son de MP con comisión de cadena` : ''}`} />
        <Indicador titulo="Facturas sin explicar" valor={cantidadYMonto(sinExplicar)} color="azul"
          detalle="No tienen cobro en MP ni en el Reporte BC" />
      </section>

      {pendientes > 0 && (
        <p className="aviso aviso-error">
          El archivo llega hasta el {fecha(r.facturas_hasta)}, así que no incluye las facturas de los últimos cobros del
          mes. Exportalo de nuevo hasta el día 5 del mes siguiente.
        </p>
      )}
      {e['Emparejado por importe'].cantidad > 0 && (
        <p className="aviso aviso-error">
          {plural(e['Emparejado por importe'].cantidad, 'factura no tiene', 'facturas no tienen')} el documento del socio y se
          {' '}emparejaron solo por importe. La cantidad de cobros sin factura es aproximada y puede tratarse de otro cobro
          {' '}del mismo importe.
        </p>
      )}

      {r.sin_factura_por_sede.length > 0 && (
        <section className="tarjeta">
          <div className="tarjeta-titulo">
            <h2>Cobros sin factura por sede</h2>
            <span className="secundario">Si a una sede le faltan todas, puede que facture con otro CUIT</span>
          </div>
          <div className="tabla-scroll">
            <table className="t t-excepciones">
              <thead>
                <tr>
                  <th scope="col">Sede</th>
                  <th scope="col" className="num">Sin factura</th>
                  <th scope="col" className="num">Cobros de la sede</th>
                  <th scope="col" className="num">Importe sin factura</th>
                </tr>
              </thead>
              <tbody>
                {r.sin_factura_por_sede.map((s) => (
                  <tr key={s.sede}>
                    <th scope="row">{sinPrefijo(s.sede)}</th>
                    <td className="num">{num(s.cantidad)}</td>
                    <td className="num">{num(s.cobros)}</td>
                    <td className="num">{pesos(s.monto)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="tarjeta">
        <div className="tarjeta-titulo">
          <h2>Detalle</h2>
          <button type="button" className="boton boton-primario" onClick={onDescargar} disabled={ocupado}>
            {descargando ? 'Descargando…' : 'Descargar detalle (.xlsx)'}
          </button>
        </div>
        {!estado ? (
          <p className="vacio">Todos los cobros tienen su factura y no sobra ninguna.</p>
        ) : (
          <>
            <div className="chips-tipo" role="group" aria-label="Estado">
              {filtros.map(([s, corto]) => (
                <button key={s} type="button" className="chip-filtro" aria-pressed={s === estado} onClick={() => setElegido(s)}>
                  {corto} <span>{num(e[s].cantidad)}</span>
                </button>
              ))}
            </div>
            {e[estado].cantidad > filas.length && (
              <span className="secundario">
                Se muestran las {num(FILAS_POR_ESTADO)} de mayor importe, de {num(e[estado].cantidad)}. El Excel las trae todas.
              </span>
            )}
            <div className="tabla-scroll">
              <table className="t t-excepciones">
                <thead>
                  <tr>
                    <th scope="col">Sede</th>
                    <th scope="col">DNI</th>
                    <th scope="col">Cobro</th>
                    <th scope="col" className="num">Importe cobrado</th>
                    <th scope="col">Boleta / ID de pago</th>
                    <th scope="col">Fecha de factura</th>
                    <th scope="col" className="num">Importe facturado</th>
                    <th scope="col">Factura / CAE</th>
                  </tr>
                </thead>
                <tbody>
                  {filas.map((d) => (
                    <tr key={`${d.id_boleta}-${d.cae}`}>
                      <td>{d.sede ? sinPrefijo(d.sede) : '—'}</td>
                      <td className="mono">{d.dni ?? '—'}</td>
                      <td>{d.fecha_cobro ?? '—'}</td>
                      <td className="num">{d.importe_cobro === null ? '—' : pesos(d.importe_cobro)}</td>
                      <td className="mono">
                        {d.id_boleta ?? '—'}
                        {d.id_boleta && <div className="secundario">{d.id_pago ?? 'sin ID de pago'}</div>}
                      </td>
                      <td>{d.fecha_factura ?? '—'}</td>
                      <td className="num">{d.importe_factura === null ? '—' : pesos(d.importe_factura)}</td>
                      <td className="mono">
                        {d.factura ?? '—'}
                        {d.cae && <div className="secundario">{d.cae}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </>
  )
}
