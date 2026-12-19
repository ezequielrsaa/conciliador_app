import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './estilos/tokens.css'
import { Acceso } from './componentes/Acceso'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Acceso />
  </StrictMode>,
)
