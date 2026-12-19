// Puerta de entrada: sin sesión muestra el ingreso; con sesión pide a la API quién es y muestra el tablero.
import { useCallback, useEffect, useState } from 'react'
import App from '../App'
import { alVencerSesion, api, ErrorApi } from '../api/client'
import { escucharSesion, salir } from '../api/sesion'
import type { Usuario } from '../api/tipos'
import { Ingreso } from './Ingreso'

export function Acceso() {
  const [sesionId, setSesionId] = useState<string | null | undefined>(undefined) // undefined = todavía no se sabe
  const [usuario, setUsuario] = useState<Usuario | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)

  useEffect(() => escucharSesion((id) => {
    setSesionId(id)
    if (id) setAviso(null)
  }), [])
  useEffect(() => alVencerSesion((mensaje) => {
    setAviso(mensaje)
    salir()
  }), [])

  const cargarUsuario = useCallback(async () => {
    setError(null)
    try {
      setUsuario(await api.yo())
    } catch (ex) {
      setUsuario(null)
      if (!(ex instanceof ErrorApi && ex.status === 401)) {
        setError(ex instanceof ErrorApi ? ex.message : 'Ocurrió un error inesperado.')
      }
    }
  }, [])

  useEffect(() => {
    setUsuario(null)
    if (sesionId) cargarUsuario()
  }, [sesionId, cargarUsuario])

  if (sesionId === null) return <Ingreso aviso={aviso} />
  // El id se compara para no mostrar ni un instante el tablero de la cuenta anterior.
  if (usuario && usuario.id === sesionId) {
    return <App key={usuario.id} usuario={usuario} onUsuarioCambiado={cargarUsuario} />
  }
  return (
    <div className="pagina">
      <main className="ingreso">
        {error ? (
          <div className="aviso aviso-error" role="alert">
            {error}
            <div className="aviso-acciones">
              <button type="button" className="boton boton-secundario" onClick={cargarUsuario}>Reintentar</button>
              <button type="button" className="boton boton-secundario" onClick={() => salir()}>Salir</button>
            </div>
          </div>
        ) : (
          <p className="vacio">Ingresando…</p>
        )}
      </main>
    </div>
  )
}
