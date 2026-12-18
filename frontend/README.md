# Frontend (React + Vite + TypeScript)

Tablero de conciliación: bloques 1–7 de `../docs/diseno/README.md`, con datos de la API.

```bash
cp .env.example .env.local   # completar VITE_SUCURSAL_ID (= SUCURSAL_ID del .env de la raíz)
npm install
npm run dev     # http://localhost:5173 (ya habilitado en CORS del backend)
npm run build   # chequeo de tipos + build a dist/
```

El backend tiene que estar corriendo (`uvicorn app.main:app --reload` en `../backend`).

## Variables (`.env.local`, no se commitea)
| Variable | Para qué |
|---|---|
| `VITE_API_URL` | URL del backend. Por defecto `http://localhost:8000` |
| `VITE_SUCURSAL_ID` | Se manda en el header `X-Sucursal-Id` (temporal hasta el login, etapa 6) |

Todo lo que empieza con `VITE_` termina en el JavaScript del navegador: **nunca** poner secretos.
Por eso no se lee el `.env` de la raíz (tiene la contraseña de la base y la secret key de Supabase).

## Estructura
```
src/api/client.ts        único acceso a la API (header de sucursal, errores legibles, subida con progreso)
src/api/tipos.ts         tipos de las respuestas
src/lib/formato.ts       números y meses en es-AR
src/estilos/tokens.css   colores, tipografías y bloques del diseño
src/componentes/         Encabezado (1), CargarMes (2), Indicadores (3), GraficoMensual (4),
                         ExcesoPorNegocio (5), Alertas (6), Historico (7)
src/App.tsx              lista de conciliaciones + mes seleccionado → detalle
```
