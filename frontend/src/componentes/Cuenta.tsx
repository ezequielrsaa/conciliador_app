// Barra de la cuenta (arriba del encabezado): quién ingresó, usuarios (admin), cambiar contraseña y salir.
import { useState, type FormEvent } from 'react'
import { cambiarPassword, salir } from '../api/sesion'
import type { Usuario } from '../api/tipos'
import { PASSWORD_MINIMO, ROLES } from '../lib/usuarios'
import { Usuarios } from './Usuarios'

type Panel = 'usuarios' | 'password' | null

export function Cuenta({ usuario, onUsuarioCambiado }: { usuario: Usuario; onUsuarioCambiado: () => void }) {
  const [panel, setPanel] = useState<Panel>(null)
  const alternar = (p: Panel) => setPanel((actual) => (actual === p ? null : p))

  return (
    <>
      <nav className="cuenta" aria-label="Cuenta">
        <span className="secundario">
          <strong>{usuario.nombre || usuario.email}</strong> · {ROLES[usuario.rol].nombre} · {usuario.sucursal}
        </span>
        <span className="cuenta-acciones">
          {usuario.rol === 'admin' && (
            <button type="button" className="enlace" aria-expanded={panel === 'usuarios'} onClick={() => alternar('usuarios')}>
              Usuarios
            </button>
          )}
          <button type="button" className="enlace" aria-expanded={panel === 'password'} onClick={() => alternar('password')}>
            Cambiar contraseña
          </button>
          <button type="button" className="enlace" onClick={() => salir()}>Salir</button>
        </span>
      </nav>
      {panel === 'usuarios' && usuario.rol === 'admin' && <Usuarios yo={usuario} onYoCambiado={onUsuarioCambiado} />}
      {panel === 'password' && <CambiarPassword email={usuario.email} onCerrar={() => setPanel(null)} />}
    </>
  )
}

function CambiarPassword({ email, onCerrar }: { email: string; onCerrar: () => void }) {
  const [actual, setActual] = useState('')
  const [nueva, setNueva] = useState('')
  const [repetida, setRepetida] = useState('')
  const [estado, setEstado] = useState<'inicial' | 'guardando' | 'listo'>('inicial')
  const [error, setError] = useState<string | null>(null)

  async function enviar(ev: FormEvent) {
    ev.preventDefault()
    if (nueva !== repetida) return setError('Las contraseñas nuevas no coinciden.')
    setEstado('guardando')
    setError(null)
    try {
      await cambiarPassword(email, actual, nueva)
      setEstado('listo')
    } catch (ex) {
      setError((ex as Error).message)
      setEstado('inicial')
    }
  }

  return (
    <section className="tarjeta" aria-labelledby="titulo-password">
      <h2 id="titulo-password">Cambiar contraseña</h2>
      {estado === 'listo' ? (
        <p className="aviso aviso-ok" role="status">Listo, cambiaste la contraseña.</p>
      ) : (
        <form className="formulario" onSubmit={enviar}>
          <input type="text" autoComplete="username" value={email} readOnly hidden />
          <label className="campo-etiqueta">
            Contraseña actual
            <input className="campo" type="password" autoComplete="current-password" required
              value={actual} onChange={(e) => setActual(e.target.value)} />
          </label>
          <label className="campo-etiqueta">
            Contraseña nueva (mínimo {PASSWORD_MINIMO})
            <input className="campo" type="password" autoComplete="new-password" required minLength={PASSWORD_MINIMO}
              value={nueva} onChange={(e) => setNueva(e.target.value)} />
          </label>
          <label className="campo-etiqueta">
            Repetí la nueva
            <input className="campo" type="password" autoComplete="new-password" required minLength={PASSWORD_MINIMO}
              value={repetida} onChange={(e) => setRepetida(e.target.value)} />
          </label>
          <button type="submit" className="boton boton-primario" disabled={estado === 'guardando'}>
            {estado === 'guardando' ? 'Guardando…' : 'Guardar'}
          </button>
          <button type="button" className="boton boton-secundario" onClick={onCerrar}>Cancelar</button>
        </form>
      )}
      {error && <p className="aviso aviso-error" role="alert">{error}</p>}
    </section>
  )
}
