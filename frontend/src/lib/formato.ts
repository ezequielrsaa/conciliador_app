// Formato es-AR para toda la interfaz: 14.461 · $765.800 · $1.028,6 M · 99,9 %

const entero = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 0 })
const unDecimal = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export const num = (n: number) => entero.format(Number(n) || 0)

/** Pesos sin centavos: $765.800 */
export const pesos = (n: number) => `$${entero.format(Math.round(Number(n) || 0))}`

/** Pesos abreviados en millones: $1.028,6 M (desde 1 millón; si no, pesos()). */
export const pesosM = (n: number) =>
  Math.abs(n) >= 1_000_000 ? `$${unDecimal.format(n / 1_000_000)} M` : pesos(n)

/** Etiquetas cortas de gráfico: $545k · $1,09 M */
export const pesosCorto = (n: number) => {
  if (Math.abs(n) >= 1_000_000)
    return `$${new Intl.NumberFormat('es-AR', { maximumFractionDigits: 2 }).format(n / 1_000_000)} M`
  if (Math.abs(n) >= 1_000) return `$${entero.format(Math.round(n / 1_000))}k`
  return pesos(n)
}

/** Eje del gráfico, sin signo: 0 · 300k · 1,2 M */
export const ejeCorto = (n: number) => {
  if (n === 0) return '0'
  if (Math.abs(n) >= 1_000_000) return `${new Intl.NumberFormat('es-AR', { maximumFractionDigits: 1 }).format(n / 1_000_000)} M`
  if (Math.abs(n) >= 1_000) return `${entero.format(n / 1_000)}k`
  return entero.format(n)
}

/** 99,9 % — trunca hacia abajo para no mostrar 100 % si falta algo. */
export const porcentaje = (fraccion: number) => {
  const p = Math.floor(fraccion * 1000) / 10
  return `${unDecimal.format(p)} %`
}

const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
  'septiembre', 'octubre', 'noviembre', 'diciembre']
export const MESES_CORTOS = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']

/** "2026-11-01" → { anio: 2026, mes: 11 } (sin Date, para no correr el día por zona horaria). */
export const partesPeriodo = (periodo: string) => {
  const [a, m] = periodo.split('-').map(Number)
  return { anio: a, mes: m }
}

/** "noviembre" (solo el nombre del mes) */
export const nombreMes = (periodo: string) => MESES[partesPeriodo(periodo).mes - 1]

/** "noviembre 2026" */
export const mesLargo = (periodo: string) => {
  const { anio, mes } = partesPeriodo(periodo)
  return `${MESES[mes - 1]} ${anio}`
}

/** "Noviembre 2026" */
export const mesTitulo = (periodo: string) => {
  const s = mesLargo(periodo)
  return s[0].toUpperCase() + s.slice(1)
}

/** "Nov 2026" */
export const mesCorto = (periodo: string) => {
  const { anio, mes } = partesPeriodo(periodo)
  return `${MESES_CORTOS[mes - 1]} ${anio}`
}

/** Nombre del mes siguiente al último cargado: "diciembre" (o "enero 2027" si cambia el año). */
export const mesSiguiente = (periodo: string | undefined) => {
  if (!periodo) return null
  const { anio, mes } = partesPeriodo(periodo)
  const sig = mes === 12 ? { anio: anio + 1, mes: 1 } : { anio, mes: mes + 1 }
  return sig.anio === anio ? MESES[sig.mes - 1] : `${MESES[sig.mes - 1]} ${sig.anio}`
}

const diaHora = new Intl.DateTimeFormat('es-AR', {
  day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
})

/** "19/12/26, 14:30" (hora local) */
export const fechaHora = (iso: string) => diaHora.format(new Date(iso))

export const plural = (n: number, uno: string, varios: string) => `${num(n)} ${n === 1 ? uno : varios}`

/** "SportClub Chango Más Talleres" → "Chango Más Talleres" (como en la maqueta). Solo para mostrar. */
export const sinPrefijo = (nombre: string) => nombre.replace(/^sport\s*club\s+/i, '').trim() || nombre
