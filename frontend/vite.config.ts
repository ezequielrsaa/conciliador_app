import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Variables: frontend/.env.local (VITE_API_URL, VITE_SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY). Ver .env.example.
// No se lee el .env de la raíz a propósito: tiene secretos del backend.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true },
})
