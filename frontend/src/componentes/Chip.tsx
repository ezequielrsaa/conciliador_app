import type { EstadoConciliacion } from '../api/tipos'

export function Chip({ estado }: { estado: EstadoConciliacion }) {
  return <span className={`chip chip-${estado}`}>{estado}</span>
}
