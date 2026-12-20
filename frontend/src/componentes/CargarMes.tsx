// Bloque 2: dos zonas de arrastre (PROCESADOR MP y REPORTE BC) + "Conciliar <mes>".
// Sube los archivos con progreso, muestra errores legibles y ofrece reemplazar si el mes ya estaba cargado.
import { useState, type DragEvent } from 'react'
import { api, ErrorApi } from '../api/client'
import type { Conciliacion } from '../api/tipos'
import { mesLargo } from '../lib/formato'

type Clave = 'mp' | 'bc'

const ZONAS: Record<Clave, { titulo: string; ayuda: string; patron: RegExp }> = {
  mp: { titulo: 'PROCESADOR MP COMISION CADENA 0', ayuda: 'Arrastrá el .xlsx de Mercado Pago', patron: /procesador|mp/i },
  bc: { titulo: 'REPORTE BC', ayuda: 'Arrastrá el .xlsx del sistema de Sport Club', patron: /reporte|bc/i },
}

type Estado =
  | { fase: 'inicial' }
  | { fase: 'subiendo'; progreso: number }
  | { fase: 'conciliando' }
  | { fase: 'error'; mensaje: string; mesRepetido: boolean }
  | { fase: 'listo'; conciliacion: Conciliacion }

interface Props {
  mesSiguiente: string | null
  onCargado: (c: Conciliacion) => void
}

export const esXlsx = (f: File) => /\.xlsx$/i.test(f.name)

function IconoSubir() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#2557D6" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 16V4M7 9l5-5 5 5M4 20h16" />
    </svg>
  )
}

/** Zona para arrastrar o elegir un .xlsx. Puede recibir más de uno: decide quien la usa. */
export function ZonaArchivo({ titulo, ayuda, archivo: f, ocupado, onArchivos }: {
  titulo: string
  ayuda: string
  archivo: File | null
  ocupado: boolean
  onArchivos: (lista: FileList | null) => void
}) {
  const [arrastrando, setArrastrando] = useState(false)

  function soltar(e: DragEvent) {
    e.preventDefault()
    setArrastrando(false)
    if (!ocupado) onArchivos(e.dataTransfer.files)
  }

  return (
    <label
      className={`zona${arrastrando ? ' zona-activa' : ''}${f ? ' zona-lista' : ''}`}
      onDragOver={(e) => { e.preventDefault(); setArrastrando(true) }}
      onDragLeave={() => setArrastrando(false)}
      onDrop={soltar}
    >
      <input
        type="file"
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        disabled={ocupado}
        onChange={(e) => { onArchivos(e.target.files); e.target.value = '' }}
        aria-label={`Elegí el archivo ${titulo}`}
      />
      <IconoSubir />
      <div className="zona-textos">
        <span className="zona-titulo">{titulo}</span>
        <span className="zona-detalle">
          {f ? `${f.name} · ${(f.size / 1024 / 1024).toLocaleString('es-AR', { maximumFractionDigits: 1 })} MB` : ayuda}
        </span>
      </div>
    </label>
  )
}

export function CargarMes({ mesSiguiente, onCargado }: Props) {
  const [archivos, setArchivos] = useState<Record<Clave, File | null>>({ mp: null, bc: null })
  const [estado, setEstado] = useState<Estado>({ fase: 'inicial' })
  const [aviso, setAviso] = useState<string | null>(null)
  const ocupado = estado.fase === 'subiendo' || estado.fase === 'conciliando'

  function recibir(zona: Clave, lista: FileList | null) {
    if (!lista || lista.length === 0) return
    setAviso(null)
    if (estado.fase !== 'subiendo' && estado.fase !== 'conciliando') setEstado({ fase: 'inicial' })
    const nuevos = { ...archivos }
    const todos = Array.from(lista)
    const invalidos = todos.filter((f) => !esXlsx(f))
    const validos = todos.filter(esXlsx)
    if (invalidos.length) setAviso(`"${invalidos[0].name}" no es un archivo .xlsx.`)
    if (validos.length === 1) {
      nuevos[zona] = validos[0]
    } else if (validos.length >= 2) {
      // Soltaron los dos juntos: se reparten por el nombre.
      for (const f of validos.slice(0, 2)) {
        const clave: Clave = /reporte\s*bc/i.test(f.name) ? 'bc' : /procesador/i.test(f.name) ? 'mp' : zona
        nuevos[clave] = f
      }
    }
    setArchivos(nuevos)
  }

  async function conciliar(reemplazar = false) {
    if (!archivos.mp || !archivos.bc) return
    setAviso(null)
    setEstado({ fase: 'subiendo', progreso: 0 })
    try {
      const c = await api.crearConciliacion(archivos.mp, archivos.bc, {
        reemplazar,
        onProgreso: (p) => setEstado(p >= 1 ? { fase: 'conciliando' } : { fase: 'subiendo', progreso: p }),
      })
      setEstado({ fase: 'listo', conciliacion: c })
      setArchivos({ mp: null, bc: null })
      onCargado(c)
    } catch (ex) {
      const mensaje = ex instanceof ErrorApi ? ex.message : 'Ocurrió un error inesperado.'
      const mesRepetido = ex instanceof ErrorApi && ex.status === 409 && /ya está cargado/i.test(mensaje)
      setEstado({ fase: 'error', mensaje, mesRepetido })
    }
  }

  // Aviso suave si el archivo parece estar en la zona equivocada.
  const sospechoso = (Object.keys(ZONAS) as Clave[]).find((k) => {
    const f = archivos[k]
    const otra: Clave = k === 'mp' ? 'bc' : 'mp'
    return f && !ZONAS[k].patron.test(f.name) && ZONAS[otra].patron.test(f.name)
  })

  return (
    <section className="tarjeta" style={{ gap: 16 }}>
      <div className="tarjeta-titulo">
        <h2>Cargar un mes nuevo</h2>
        <span className="secundario">El programa concilia y guarda solo el resumen y las excepciones</span>
      </div>

      <div className="carga">
        {(Object.keys(ZONAS) as Clave[]).map((k) => (
          <ZonaArchivo key={k} titulo={ZONAS[k].titulo} ayuda={ZONAS[k].ayuda} archivo={archivos[k]} ocupado={ocupado}
            onArchivos={(lista) => recibir(k, lista)} />
        ))}
        <button
          type="button"
          className="boton boton-negro"
          style={{ flex: '0 0 auto' }}
          disabled={!archivos.mp || !archivos.bc || ocupado}
          onClick={() => conciliar()}
        >
          {ocupado ? 'Conciliando…' : mesSiguiente ? `Conciliar ${mesSiguiente}` : 'Conciliar'}
        </button>
      </div>

      {aviso && <p className="aviso aviso-error">{aviso}</p>}
      {sospechoso && !ocupado && (
        <p className="aviso aviso-error">
          Revisá los archivos: "{archivos[sospechoso]!.name}" parece ir en la otra zona.
        </p>
      )}

      {estado.fase === 'subiendo' && (
        <div role="status" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span className="secundario">Subiendo archivos… {Math.round(estado.progreso * 100)} %</span>
          <div className="progreso"><div style={{ width: `${estado.progreso * 100}%` }} /></div>
        </div>
      )}
      {estado.fase === 'conciliando' && (
        <div role="status" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span className="secundario">Conciliando y guardando… puede tardar unos 15 segundos.</span>
          <div className="progreso progreso-indeterminado"><div /></div>
        </div>
      )}
      {estado.fase === 'error' && (
        <div className="aviso aviso-error" role="alert">
          <strong>No se pudo conciliar.</strong> {estado.mensaje}
          {estado.mesRepetido && (
            <>
              <br />
              Si querés reemplazar el mes con estos archivos, se borra la conciliación anterior (incluidos los
              estados de reclamo y las notas).
              <div className="aviso-acciones">
                <button type="button" className="boton boton-negro" onClick={() => conciliar(true)}>
                  Reemplazar el mes
                </button>
                <button type="button" className="boton boton-secundario" onClick={() => setEstado({ fase: 'inicial' })}>
                  Cancelar
                </button>
              </div>
            </>
          )}
        </div>
      )}
      {estado.fase === 'listo' && (
        <p className="aviso aviso-ok" role="status">
          Listo: {mesLargo(estado.conciliacion.periodo)} quedó conciliado y guardado.
        </p>
      )}
    </section>
  )
}
