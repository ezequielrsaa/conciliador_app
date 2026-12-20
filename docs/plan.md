# Plan de trabajo

Tildar cada tarea al terminarla y anotar decisiones nuevas en `CLAUDE.md`.

## Etapa 1 — Motor de conciliación ✅
- [x] `engine.py`: lectura y validación de los .xlsx, cruce, estados, alertas, resumen por negocio
- [x] Tests sintéticos (`tests/test_engine.py`)
- [x] Tests de regresión con oct/nov 2026 reales (`tests/test_datos_reales.py`, pasan)
- [x] CLI `scripts/conciliar_cli.py` con exportación de excepciones a Excel

## Etapa 2 — API sin base de datos ✅
- [x] FastAPI: `GET /health`, `POST /conciliaciones/preview`, `POST /conciliaciones/preview/excepciones.xlsx`
- [x] Tests de API (`tests/test_api.py`)
- [x] Medir tiempo y memoria con el Reporte BC real (~24 MB, 126 mil filas): **~12 s y ~800 MB de pico** con `python-calamine` (con openpyxl eran ~31 s solo de lectura). Queda síncrono, sin jobs. El servidor necesita ≥ 1 GB de RAM.

## Etapa 3 — Base de datos (Supabase) ✅
- [x] Crear proyecto Supabase y completar `.env` (guía: `docs/supabase.md`). Gratis para desarrollo; Pro antes de producción (el gratuito se pausa tras 1 semana sin uso)
- [x] Revisar `db/migrations/001_init.sql` y agregar `002_storage_bucket.sql`; probadas en Postgres 16 con `db/test_stubs.sql`
- [x] Aplicar migraciones en Supabase: `python -m scripts.aplicar_migraciones`
- [x] Capa de acceso a datos separada (`app/db/repositorio.py`, psycopg directo a Postgres)
- [x] `POST /conciliaciones`: concilia y guarda en una transacción; detecta el mes del archivo MP; 409 si el mes ya está (salvo `reemplazar=true`) o si un archivo ya se cargó en otro mes; 422 si el periodo no coincide
- [x] Guardar los .xlsx originales en Supabase Storage (`app/storage.py`; si falla la subida, no se guarda nada)
- [x] Probar la subida real a Storage contra el proyecto de Supabase (secret key `sb_secret_`: va solo en el header `apikey`)
- [x] `GET /conciliaciones`, `GET /conciliaciones/{id}`, `GET /conciliaciones/{id}/excepciones`, `GET /conciliaciones/{id}/excepciones.xlsx`
- [x] `PATCH /conciliaciones/{id}` (estado) y `PATCH /excepciones/{id}` (`estado_reclamo`, `nota`)
- [x] Scripts `crear_sucursal` y `cargar_historico` (oct y nov 2026 cargan en ~11 s cada uno, con los números esperados)
- [x] Crear la sucursal y cargar oct/nov 2026 en Supabase (números OK, 4 archivos en Storage)
- [x] Tests de base y API (`tests/test_db.py`, necesitan `TEST_DATABASE_URL`)

## Etapa 4 — Frontend (React + Vite + TypeScript) ✅
- [x] Crear proyecto en `frontend/` (ver `frontend/README.md`)
- [x] Replicar `docs/diseno/tablero.html` como componentes (bloques 1–7 de `docs/diseno/README.md`), con datos reales de oct/nov
- [x] API para el tablero: `GET /conciliaciones` suma montos de faltantes (precio final) y monto conciliado (recibido); `GET /conciliaciones/{id}` trae `alertas`
- [x] Carga de archivos con progreso y errores legibles (formato inválido, mes ya cargado), en `CargarMes.tsx`. Probada desde el navegador por el desarrollador
- [x] Gráficos (barras apiladas por mes con Recharts, barras por negocio con CSS)
- [x] Vista de excepciones del mes (bloque 8, `Excepciones.tsx`): filtros por tipo, sede/negocio y estado; estado de reclamo y notas por fila; estado del mes
- [x] Formato es-AR en todos los números (`src/lib/formato.ts`)

## Etapa 5 — Alertas automáticas ✅
- [x] Regla de sede de los faltantes (`negocio_vendedor` → `negocio`) en `app/conciliacion/sedes.py`, con tests (`test_sedes.py`). Misma regla en `frontend/src/lib/sedes.ts`
- [x] Implementar las reglas de `docs/modelo-datos.md` como funciones puras con tests (`app/alertas.py`, `tests/test_alertas.py`)
- [x] Generarlas al guardar cada conciliación (misma transacción; recalcula también los meses posteriores)
- [x] Script `recalcular_alertas` para el histórico
- [x] Correr `recalcular_alertas` en Supabase: oct 0 alertas, nov 5 (Banco Nación + comisión persistente de 4 negocios)
- [x] Tests de base de alertas (`tests/test_db.py`, Postgres en Docker): 10 pasan

## Etapa 6 — Login y sucursales ✅
- [x] Supabase Auth (email + contraseña): la API valida el JWT (`app/auth.py`) y el tablero pide ingreso
- [x] Roles `admin` / `carga` / `consulta`; probar que una sucursal no ve datos de otra (test de RLS)
- [x] Pantalla de administración de usuarios de la sucursal (admin)
- [x] Auditoría: columnas `actualizado_por` (uuid del usuario, de `auth.uid()`/JWT) y `actualizado_en` en `excepciones` y `conciliaciones`; completarlas en cada PATCH para saber quién marcó un reclamo, escribió una nota o cambió el estado
- [x] Activar en Supabase (pasos en `docs/supabase.md`, sección 5): registro público desactivado, migración `003`, primer admin, `frontend/.env.local`

## Etapa 7 — Puesta en producción (después de la etapa 8)
Decidido en dic 2026: no se publica hasta tener la conciliación contra ARCA.
- [ ] Pasar el proyecto de Supabase (`sp_conciliaciones`, región sa-east-1) a plan Pro: el gratuito se pausa tras 1 semana sin uso
- [ ] Deploy backend en Render (instancia con ≥ 1 GB de RAM) y frontend (Vercel o Netlify)
- [ ] CORS: permitir el dominio del frontend (hoy solo `http://localhost:5173`)
- [ ] Recuperación de contraseña por mail (necesita un SMTP propio en Supabase; hoy la cambia el admin)
- [ ] Dominio, HTTPS, backups de Supabase, monitoreo de errores
- [ ] Instructivo de uso para las usuarias (adaptar el Doc existente)

## Etapa 8 — Conciliación MP vs ARCA
Diseño y reglas en `docs/conciliacion-arca.md`.

Primera parte, sin guardar ✅
- [x] Motor `app/conciliacion/arca.py` con tests sintéticos (`tests/test_arca.py`), sin tocar `engine.py`
- [x] Facturas en efectivo explicadas con el Reporte BC
- [x] API `POST /conciliaciones/{id}/arca` (+ `/excepciones.xlsx`): usa los originales de MP y BC de Storage
- [x] Tab "MP vs ARCA" y aviso si el export no cubre los primeros días del mes siguiente

Segunda parte, espera archivos reales
- [ ] Resolver las preguntas abiertas de `docs/conciliacion-arca.md` (qué CUIT factura, qué archivo de MP, importe, DNI)
- [ ] Conseguir los archivos de un mes (Mis Comprobantes hasta el día 5 del mes siguiente + MP), validar las reglas y fijarlas como test de regresión
- [ ] Migración nueva: guardar resultado, histórico, reclamos y notas; alertas propias

## Ideas para más adelante
- Modelo de predicción de cobros fallidos (requiere exportar cobros rechazados/reintentos, que hoy los reportes no traen).
- Proyección de cobranza mensual (requiere ≥ 24 meses de historia).
