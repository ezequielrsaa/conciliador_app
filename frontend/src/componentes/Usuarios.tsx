// Administración de usuarios de la sucursal (solo admin). La baja desactiva: el historial de cambios se conserva.
import { useEffect, useState, type FormEvent } from 'react'
import { api, ErrorApi } from '../api/client'
import type { Rol, Usuario, UsuarioSucursal } from '../api/tipos'
import { PASSWORD_MINIMO, ROLES } from '../lib/usuarios'

const LISTA_ROLES = Object.keys(ROLES) as Rol[]
const mensaje = (ex: unknown) => (ex instanceof ErrorApi ? ex.message : 'Ocurrió un error inesperado.')

export function Usuarios({ yo, onYoCambiado }: { yo: Usuario; onYoCambiado: () => void }) {
  const [usuarios, setUsuarios] = useState<UsuarioSucursal[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const [ocupado, setOcupado] = useState(false)
  const [passwordDe, setPasswordDe] = useState<UsuarioSucursal | null>(null)

  useEffect(() => {
    api.listarUsuarios().then(setUsuarios).catch((ex) => setError(mensaje(ex)))
  }, [])

  /** Corre una acción, muestra el resultado y refresca la lista. Devuelve si salió bien. */
  async function hacer(accion: () => Promise<unknown>, listo: string): Promise<boolean> {
    setOcupado(true)
    setError(null)
    setAviso(null)
    try {
      await accion()
      setAviso(listo)
      setUsuarios(await api.listarUsuarios())
      return true
    } catch (ex) {
      setError(mensaje(ex))
      return false
    } finally {
      setOcupado(false)
    }
  }

  async function cambiar(u: UsuarioSucursal, cambio: { rol?: Rol; activo?: boolean }, listo: string) {
    const soyYo = u.id === yo.id
    if (soyYo && !window.confirm('Es tu propio usuario: vas a dejar de administrar la sucursal. ¿Seguimos?')) return
    const ok = await hacer(async () => {
      await api.actualizarUsuario(u.id, cambio)
      if (soyYo) onYoCambiado()
    }, listo)
    if (ok && passwordDe?.id === u.id) setPasswordDe(null)
  }

  return (
    <section className="tarjeta" aria-labelledby="titulo-usuarios">
      <div className="tarjeta-titulo">
        <h2 id="titulo-usuarios">Usuarios de {yo.sucursal}</h2>
        <span className="secundario">
          {LISTA_ROLES.map((r) => `${ROLES[r].nombre}: ${ROLES[r].detalle}`).join(' · ')}
        </span>
      </div>

      {error && <p className="aviso aviso-error" role="alert">{error}</p>}
      {aviso && <p className="aviso aviso-ok" role="status">{aviso}</p>}

      {usuarios === null ? (
        !error && <p className="vacio">Cargando usuarios…</p>
      ) : (
        <div className="tabla-scroll">
          <table className="t t-excepciones">
            <thead>
              <tr>
                <th scope="col">Nombre</th>
                <th scope="col">Email</th>
                <th scope="col">Rol</th>
                <th scope="col">Estado</th>
                <th scope="col">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {usuarios.map((u) => (
                <tr key={u.id}>
                  <th scope="row">{u.nombre}{u.id === yo.id && ' (vos)'}</th>
                  <td>{u.email}</td>
                  <td>
                    <select className="selector selector-chico" value={u.rol} disabled={ocupado || !u.activo}
                      aria-label={`Rol de ${u.nombre}`}
                      onChange={(e) => {
                        const rol = e.target.value as Rol
                        cambiar(u, { rol }, `${u.nombre} ahora tiene el rol ${ROLES[rol].nombre}.`)
                      }}>
                      {LISTA_ROLES.map((r) => <option key={r} value={r}>{ROLES[r].nombre}</option>)}
                    </select>
                  </td>
                  <td>{u.activo ? 'Activo' : 'Dado de baja'}</td>
                  <td>
                    <span className="cuenta-acciones">
                      {u.activo && u.id !== yo.id && (
                        <button type="button" className="enlace" disabled={ocupado} onClick={() => setPasswordDe(u)}>
                          Nueva contraseña
                        </button>
                      )}
                      <button type="button" className="enlace" disabled={ocupado}
                        onClick={() => cambiar(u, { activo: !u.activo },
                          u.activo ? `${u.nombre} ya no puede entrar.` : `${u.nombre} puede volver a entrar.`)}>
                        {u.activo ? 'Dar de baja' : 'Reactivar'}
                      </button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {passwordDe && (
        <FormPassword key={passwordDe.id} usuario={passwordDe} ocupado={ocupado} onCancelar={() => setPasswordDe(null)}
          onGuardar={async (password) => {
            const ok = await hacer(() => api.cambiarPasswordDe(passwordDe.id, password),
              `Contraseña cambiada. Pasásela a ${passwordDe.nombre} y pedile que la cambie al entrar.`)
            if (ok) setPasswordDe(null)
          }} />
      )}

      <FormAlta ocupado={ocupado}
        onCrear={(nuevo) => hacer(() => api.crearUsuario(nuevo),
          `Usuario creado. Pasale a ${nuevo.nombre} el email y la contraseña, y pedile que la cambie al entrar.`)} />
    </section>
  )
}

function FormPassword({ usuario, ocupado, onGuardar, onCancelar }: {
  usuario: UsuarioSucursal
  ocupado: boolean
  onGuardar: (password: string) => void
  onCancelar: () => void
}) {
  const [password, setPassword] = useState('')
  return (
    <form className="formulario" onSubmit={(ev) => { ev.preventDefault(); onGuardar(password) }}>
      <label className="campo-etiqueta">
        Contraseña provisoria para {usuario.nombre} (mínimo {PASSWORD_MINIMO})
        <input className="campo" type="text" autoComplete="off" required minLength={PASSWORD_MINIMO} autoFocus
          value={password} onChange={(e) => setPassword(e.target.value)} />
      </label>
      <button type="submit" className="boton boton-primario" disabled={ocupado}>Guardar contraseña</button>
      <button type="button" className="boton boton-secundario" onClick={onCancelar}>Cancelar</button>
    </form>
  )
}

const VACIO = { nombre: '', email: '', rol: 'carga' as Rol, password: '' }

function FormAlta({ ocupado, onCrear }: { ocupado: boolean; onCrear: (u: typeof VACIO) => Promise<boolean> }) {
  const [datos, setDatos] = useState(VACIO)
  const poner = (cambio: Partial<typeof VACIO>) => setDatos((d) => ({ ...d, ...cambio }))

  async function enviar(ev: FormEvent) {
    ev.preventDefault()
    if (await onCrear(datos)) setDatos(VACIO)
  }

  return (
    <form className="formulario" onSubmit={enviar} aria-label="Agregar usuario">
      <label className="campo-etiqueta">
        Nombre
        <input className="campo" type="text" autoComplete="off" required value={datos.nombre}
          onChange={(e) => poner({ nombre: e.target.value })} />
      </label>
      <label className="campo-etiqueta">
        Email
        <input className="campo" type="email" autoComplete="off" required value={datos.email}
          onChange={(e) => poner({ email: e.target.value })} />
      </label>
      <label className="campo-etiqueta">
        Rol
        <select className="campo" value={datos.rol} onChange={(e) => poner({ rol: e.target.value as Rol })}>
          {LISTA_ROLES.map((r) => <option key={r} value={r}>{ROLES[r].nombre}</option>)}
        </select>
      </label>
      <label className="campo-etiqueta">
        Contraseña provisoria (mínimo {PASSWORD_MINIMO})
        <input className="campo" type="text" autoComplete="off" required minLength={PASSWORD_MINIMO}
          value={datos.password} onChange={(e) => poner({ password: e.target.value })} />
      </label>
      <button type="submit" className="boton boton-primario" disabled={ocupado}>Agregar usuario</button>
    </form>
  )
}
