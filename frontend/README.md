# Frontend (React + Vite + TypeScript)

Tablero de conciliación: bloques 1–7 de `../docs/diseno/README.md`, con datos de la API.

```bash
cp .env.example .env.local   # completar la URL y la publishable key de Supabase
npm install
npm run dev     # http://localhost:5173 (ya habilitado en CORS del backend)
npm run build   # chequeo de tipos + build a dist/
```

El backend tiene que estar corriendo (`uvicorn app.main:app --reload` en `../backend`).

## Variables (`.env.local`, no se commitea)
| Variable | Para qué |
|---|---|
| `VITE_API_URL` | URL del backend. Por defecto `http://localhost:8000` |
| `VITE_SUPABASE_URL` | Proyecto de Supabase, para iniciar sesión |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | Clave pública (`sb_publishable_...`). **Nunca** la secret key (`sb_secret_...`) |

Todo lo que empieza con `VITE_` termina en el JavaScript del navegador: **nunca** poner secretos.
Por eso no se lee el `.env` de la raíz (tiene la contraseña de la base y la secret key de Supabase).

## Estructura
```
src/api/client.ts        único acceso a la API (token de la sesión, errores legibles, subida con progreso)
src/api/sesion.ts        ingreso, salida y contraseña (supabase-js se usa solo acá)
src/api/tipos.ts         tipos de las respuestas
src/lib/formato.ts       números y meses en es-AR
src/estilos/tokens.css   colores, tipografías y bloques del diseño
src/componentes/         Encabezado (1), CargarMes (2), Indicadores (3), GraficoMensual (4),
                         ExcesoPorNegocio (5), Alertas (6), Historico (7)
src/componentes/Acceso   sin sesión → Ingreso; con sesión → GET /yo → App. Cuenta (barra) y Usuarios (admin)
src/App.tsx              lista de conciliaciones + mes seleccionado → detalle
```
