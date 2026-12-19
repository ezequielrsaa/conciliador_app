# Conectar el proyecto a Supabase (nube)

Lo hace el desarrollador una sola vez. Las claves van **solo** en `.env` (ya está en `.gitignore`); nunca en el código ni en un chat.

## 1. Crear el proyecto
1. Entrá a https://supabase.com con tu cuenta y creá un proyecto nuevo (plan gratuito para desarrollo).
2. Región: la más cercana a Buenos Aires (São Paulo).
3. Anotá la **contraseña de la base** que elegís: la vas a necesitar en el paso 2.

> El plan gratuito pausa el proyecto tras 1 semana sin uso: se reactiva desde el panel. Antes de que lo usen las empleadas, pasarlo a Pro.

## 2. Completar `.env`
Copiá `.env.example` a `.env` en la raíz del proyecto y completá:

| Variable | Dónde está en Supabase |
|---|---|
| `DATABASE_URL` | Botón **Connect** del proyecto → cadena de conexión **Session pooler** (funciona con IPv4). Reemplazá `[YOUR-PASSWORD]` por la contraseña del paso 1 |
| `SUPABASE_URL` | `https://<ref>.supabase.co` (también aparece en el diálogo Connect) |
| `SUPABASE_SERVICE_ROLE_KEY` | Project Settings → API Keys → **secret key** (`sb_secret_...`). La `service_role` legacy también funciona, pero Supabase la da de baja en 2027. Da acceso total: solo para el backend |

Si los nombres del panel cambiaron, buscá "connection string" y "service role" en la documentación de Supabase.

## 3. Crear las tablas y cargar el histórico
Desde `backend/`, con el entorno virtual activado:

```bash
python -m scripts.aplicar_migraciones           # crea tablas, RLS y el bucket "reportes"
python -m scripts.crear_sucursal "Sport Club - Cobranza"
#   → copiá el id que imprime en SUCURSAL_ID del .env
python -m scripts.cargar_historico              # carga oct y nov 2026 desde CONCILIADOR_DATOS
```

Resultado esperado de `cargar_historico`:
```
2026-10: OK en ~11s — 13588 cobros MP, 0 faltan en BC, 39 alertas, exceso $363,910.00
2026-11: OK en ~11s — 14461 cobros MP, 13 faltan en BC, 33 alertas, exceso $328,090.00
```
En el panel de Supabase: Table Editor → `conciliaciones` (2 filas) y Storage → `reportes` (4 archivos).

## 4. Probar la API
```bash
uvicorn app.main:app --reload
```
`http://localhost:8000/health` tiene que responder `{"ok": true}`. El resto de la API pide iniciar sesión (paso 5).

## 5. Activar el login (etapa 6)
En este orden: con el código nuevo, sin usuario no se entra al tablero.

1. En el panel de Supabase, Authentication → Sign In / Providers: desactivá el registro público (**Allow new users to sign up**).
   Igual, quien se registre solo no ve nada: hace falta una fila en `usuarios`.
2. `python -m scripts.aplicar_migraciones` (aplica `003_usuarios_auditoria.sql`).
3. Primer admin, en la sucursal `SUCURSAL_ID` del `.env` (la contraseña se pide por teclado):
   `python -m scripts.crear_usuario email@ejemplo.com "Nombre"`
4. En `frontend/.env.local`: `VITE_SUPABASE_URL` y `VITE_SUPABASE_PUBLISHABLE_KEY` (Project Settings → API Keys → **publishable key**).
   Reiniciá `npm run dev`.

Los demás usuarios se crean desde el tablero: **Usuarios** (solo admin).

## Notas técnicas
- El backend se conecta directo a Postgres con el usuario de la base, que **saltea RLS**. Por eso todas las consultas de `app/db/repositorio.py` filtran por `sucursal_id`. RLS protege la API REST de Supabase, a la que cualquier usuario logueado puede llamar: ve solo su sucursal y no puede escribir nada. Toda escritura pasa por el backend.
- `SUCURSAL_ID` lo usan solo los scripts. La API toma la sucursal y el rol de la tabla `usuarios`, en cada pedido.
- `prepare_threshold=None` en psycopg es necesario para el pooler de Supabase.
- Los tests (`tests/test_db.py`) NO usan Supabase: necesitan un Postgres vacío y descartable en `TEST_DATABASE_URL` (por ejemplo `docker run -d -e POSTGRES_PASSWORD=test -p 5544:5432 postgres:16`). Las migraciones se prueban ahí con `db/test_stubs.sql`, que imita `auth` y `storage`.
