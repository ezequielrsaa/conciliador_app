// Pantalla de ingreso (email y contraseña). Las cuentas las crea el admin de la sucursal.
import { useState, type FormEvent } from 'react'
import { hayConfiguracion, ingresar } from '../api/sesion'

export function Ingreso({ aviso }: { aviso?: string | null }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [ingresando, setIngresando] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function enviar(ev: FormEvent) {
    ev.preventDefault()
    setIngresando(true)
    setError(null)
    try {
      await ingresar(email, password) // al iniciar la sesión, Acceso.tsx muestra el tablero
    } catch (ex) {
      setError((ex as Error).message)
      setIngresando(false)
    }
  }

  return (
    <div className="pagina">
      <main className="ingreso">
        <div className="encabezado-textos">
          <span className="etiqueta">SPORT CLUB · COBRANZA</span>
          <h1>Conciliación Mercado Pago vs Reporte BC</h1>
        </div>
        {hayConfiguracion ? (
          <form className="tarjeta" onSubmit={enviar}>
            <h2>Ingresá con tu usuario</h2>
            {aviso && !error && <p className="aviso aviso-error" role="status">{aviso}</p>}
            <label className="campo-etiqueta">
              Email
              <input className="campo" type="email" autoComplete="username" required autoFocus
                value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label className="campo-etiqueta">
              Contraseña
              <input className="campo" type="password" autoComplete="current-password" required
                value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            {error && <p className="aviso aviso-error" role="alert">{error}</p>}
            <button type="submit" className="boton boton-primario" disabled={ingresando}>
              {ingresando ? 'Ingresando…' : 'Ingresar'}
            </button>
            <span className="secundario">
              ¿Olvidaste la contraseña? Pedile una nueva a quien administra los usuarios de tu sucursal.
            </span>
          </form>
        ) : (
          <p className="aviso aviso-error" role="alert">
            Falta completar VITE_SUPABASE_URL y VITE_SUPABASE_PUBLISHABLE_KEY en frontend/.env.local.
          </p>
        )}
      </main>
    </div>
  )
}
