// Bloque 4: monto con problemas por mes del año (barras apiladas: exceso de comisión + cobros faltantes).
// Meses posteriores al último cargado: barra punteada vacía. Etiqueta de valor solo en los picos.
import { useEffect, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import type { Conciliacion } from '../api/tipos'
import { ejeCorto, MESES_CORTOS, partesPeriodo, pesos, pesosCorto } from '../lib/formato'

interface Props {
  conciliaciones: Conciliacion[]
  periodoSeleccionado: string
}

interface Punto {
  etiqueta: string
  exceso: number
  faltantes: number
  pendiente: number
  total: number
  cargado: boolean
  pico: boolean
  seleccionado: boolean
}

const AZUL = '#2557D6'
const NARANJA = '#E07A1F'

function armarDatos(conciliaciones: Conciliacion[], periodoSeleccionado: string): Punto[] {
  const { anio, mes: mesSel } = partesPeriodo(periodoSeleccionado)
  const porMes = new Map<number, Conciliacion>()
  for (const c of conciliaciones) {
    const p = partesPeriodo(c.periodo)
    if (p.anio === anio) porMes.set(p.mes, c)
  }
  // Último mes cargado (de cualquier año) para saber qué meses son "futuros".
  const ultimo = conciliaciones.reduce((max, c) => (c.periodo > max ? c.periodo : max), '')
  const ult = ultimo ? partesPeriodo(ultimo) : { anio, mes: 0 }

  const puntos: Punto[] = MESES_CORTOS.map((etiqueta, i) => {
    const mes = i + 1
    const c = porMes.get(mes)
    const exceso = c ? Number(c.exceso_comision) : 0
    const faltantes = c ? Number(c.falta_en_bc_monto) : 0
    return {
      etiqueta, exceso, faltantes, pendiente: 0, total: exceso + faltantes,
      cargado: !!c, pico: false, seleccionado: mes === mesSel,
    }
  })

  const totales = puntos.filter((p) => p.cargado).map((p) => p.total).sort((a, b) => a - b)
  const maximo = totales.at(-1) ?? 0
  const mediana = totales.length ? totales[Math.floor((totales.length - 1) / 2)] : 0
  puntos.forEach((p, i) => {
    const futuro = anio > ult.anio || (anio === ult.anio && i + 1 > ult.mes)
    if (!p.cargado && futuro) p.pendiente = maximo * 0.15 || 1
    // Pico: el máximo del año y cualquier mes que supere en 40 % a la mediana.
    p.pico = p.cargado && p.total > 0 && (p.total === maximo || (totales.length > 2 && p.total >= mediana * 1.4))
  })
  return puntos
}

/** Tramo de arriba con 2 px de aire sobre el de abajo (como en la maqueta). */
function TramoSeparado(p: { x?: number; y?: number; width?: number; height?: number; fill?: string }) {
  const alto = Math.max(0, Number(p.height) - 2)
  if (!alto) return <g />
  return <rect x={p.x} y={p.y} width={p.width} height={alto} fill={p.fill} />
}

function TickMes(props: { x?: number | string; y?: number | string; payload?: { value: string; index: number }; datos: Punto[]; compacto: boolean }) {
  const { x = 0, y = 0, payload, datos, compacto } = props
  const sel = payload ? datos[payload.index]?.seleccionado : false
  return (
    <text x={Number(x)} y={Number(y) + 14} textAnchor="middle" fontSize={12}
      fill={sel ? '#12161C' : '#5B6472'} fontWeight={sel ? 600 : 400}>
      {compacto ? payload?.value.charAt(0) : payload?.value}
    </text>
  )
}

function Ayuda({ active, payload }: { active?: boolean; payload?: ReadonlyArray<{ payload: Punto }> }) {
  const p = payload?.[0]?.payload
  if (!active || !p) return null
  return (
    <div style={{ background: '#FFFFFF', border: '1px solid #E3E6EB', borderRadius: 8, padding: '10px 12px', fontSize: 13 }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{p.etiqueta}</div>
      {p.cargado ? (
        <>
          <div>Exceso de comisión: <strong>{pesos(p.exceso)}</strong></div>
          <div>Cobros faltantes: <strong>{pesos(p.faltantes)}</strong></div>
        </>
      ) : (
        <div style={{ color: '#5B6472' }}>Mes sin cargar</div>
      )}
    </div>
  )
}

/** true si la pantalla es angosta: los meses van con la inicial para que no se pisen. */
function useCompacto(limite = 560) {
  const consulta = `(max-width: ${limite}px)`
  const [compacto, setCompacto] = useState(() => window.matchMedia(consulta).matches)
  useEffect(() => {
    const mq = window.matchMedia(consulta)
    const cambio = () => setCompacto(mq.matches)
    mq.addEventListener('change', cambio)
    return () => mq.removeEventListener('change', cambio)
  }, [consulta])
  return compacto
}

export function GraficoMensual({ conciliaciones, periodoSeleccionado }: Props) {
  const compacto = useCompacto()
  const datos = armarDatos(conciliaciones, periodoSeleccionado)
  const { anio } = partesPeriodo(periodoSeleccionado)

  return (
    <section className="tarjeta grafico-mensual">
      <div className="tarjeta-titulo">
        <h2>Monto con problemas por mes, {anio}</h2>
        <div className="leyenda">
          <span><i style={{ background: AZUL }} />Exceso de comisión</span>
          <span><i style={{ background: NARANJA }} />Cobros faltantes</span>
        </div>
      </div>
      <div role="img" aria-label={`Monto con problemas por mes de ${anio}: exceso de comisión de cadena y cobros faltantes`}>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={datos} margin={{ top: 24, right: 8, bottom: 0, left: 0 }} barCategoryGap="22%">
            <CartesianGrid vertical={false} stroke="#E3E6EB" />
            <XAxis dataKey="etiqueta" axisLine={false} tickLine={false} interval={0}
              tick={(p) => <TickMes {...p} datos={datos} compacto={compacto} />} />
            <YAxis axisLine={false} tickLine={false} tickFormatter={ejeCorto} width={48}
              tick={{ fontSize: 12, fill: '#5B6472' }} tickCount={5} />
            <Tooltip content={<Ayuda />} cursor={{ fill: '#F4F5F7' }} />
            <Bar dataKey="exceso" stackId="m" fill={AZUL} maxBarSize={40} isAnimationActive={false} />
            <Bar dataKey="faltantes" stackId="m" fill={NARANJA} maxBarSize={40} isAnimationActive={false}
              shape={TramoSeparado}>
              <LabelList
                dataKey="total"
                content={(p) => {
                  const i = Number(p.index)
                  if (!datos[i]?.pico) return null
                  const x = Number(p.x) + Number(p.width) / 2
                  return (
                    <text x={x} y={Number(p.y) - 8} textAnchor="middle" fontSize={12} fontWeight={600} fill="#12161C">
                      {pesosCorto(datos[i].total)}
                    </text>
                  )
                }}
              />
            </Bar>
            <Bar dataKey="pendiente" stackId="m" fill="none" stroke="#C4C9D1" strokeDasharray="4 3"
              radius={3} maxBarSize={40} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="secundario" style={{ margin: 0 }}>
        Exceso de comisión: comisión de cadena mayor al precio. Faltantes: cobros de MP que no figuran en el Reporte BC.
      </p>
    </section>
  )
}
