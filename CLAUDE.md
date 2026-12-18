# Conciliador MP vs Reporte BC — contexto para Claude Code

Aplicación web para conciliar cada mes los cobros de **Mercado Pago** contra el **Reporte BC** que sale del
sistema de **Sport Club**, guardar el histórico y mostrar un tablero con alertas.
Este proyecto nació de una conversación en claude.ai (dic 2026); todo lo decidido ahí está resumido acá y en `docs/`.

**Antes de empezar cualquier tarea, leé `docs/plan.md`** (qué está hecho y qué sigue) y el doc de `docs/` que corresponda.
Al terminar una tarea: tildala en `docs/plan.md` y anotá acá cualquier decisión nueva.

## Negocio
- Desarrollador: vende automatizaciones a negocios locales en Buenos Aires.
- Cliente: cobranza de Sport Club (Romina). Hoy la conciliación la hacen **dos empleadas** con una plantilla Excel.
- Objetivo comercial: venderlo también a **otras sucursales** → producto multi-sucursal con licencia de uso
  (el software es del desarrollador; los datos de socios son de cada sucursal).
- Valor: en nov 2026 detectó $765.800 de cobros no informados por el sistema y $328.090 de exceso de comisión.

## Decisiones tomadas
| Tema | Decisión | Por qué |
|---|---|---|
| Tipo de app | Web, multi-usuario, multi-sucursal | 2 usuarias hoy, más sucursales después |
| Backend | Python + FastAPI | El procesamiento es pandas; los .xlsx (~24 MB) se procesan en el servidor, no en el navegador |
| Frontend | React + Vite + TypeScript | Acordado con el desarrollador |
| Base de datos | PostgreSQL en **Supabase** (plan Pro) | Datos tabulares y agregaciones (GROUP BY), constraints, RLS para aislar sucursales, Auth + Storage incluidos. Mongo descartado. Para datos de forma variable: columnas JSONB |
| Qué se guarda | Resúmenes por mes y negocio + excepciones + alertas | No los 126 mil registros por mes; el histórico queda liviano |
| Datos personales | Solo DNI e IDs de pago/boleta | Minimizar exposición; nada de email ni teléfono |
| Acceso a datos | Capa separada (`app/db/`) | Poder cambiar de proveedor sin rehacer la app |
| Tolerancia | $0,01 por defecto, configurable | Igual que la plantilla Excel |
| Lectura de .xlsx | `python-calamine` (fallback openpyxl) y solo las columnas usadas | Reporte BC: ~12 s y ~800 MB de pico por conciliación. Síncrono, sin jobs. Servidor con ≥ 1 GB de RAM |
| Conexión a la base | psycopg directo a Postgres (Session pooler de Supabase), no el cliente REST | Transacciones reales: un mes se guarda completo o nada |
| Archivos originales | Supabase Storage, bucket privado `reportes`, ruta `<sucursal>/<AAAA-MM>/` | Auditoría. Si falla la subida, se deshace la transacción |
| Mes de la conciliación | Se detecta de la Fecha de Aprobación del archivo MP; si el usuario indica otro, error 422 | Evita cargar un reporte en el mes equivocado |
| Duplicados | 409 si el mes ya está cargado (salvo `reemplazar=true`) o si un archivo (sha256) ya se usó en otro mes | |
| Sucursal sin login (temporal) | Header `X-Sucursal-Id` o `SUCURSAL_ID` del `.env` | Hasta la etapa 6 (Supabase Auth + JWT) |

## Estructura
```
backend/
  app/conciliacion/engine.py   motor (funciones puras, sin DB) ← validado con datos reales
  app/db/repositorio.py        TODA la SQL (psycopg). Filtra siempre por sucursal_id
  app/servicios.py             casos de uso (cargar_conciliacion) usados por API y scripts
  app/storage.py               subida de originales a Supabase Storage (StorageNulo en dev/tests)
  app/config.py                variables de entorno (lee ../.env)
  app/main.py                  API FastAPI
  scripts/                     conciliar_cli, aplicar_migraciones, crear_sucursal, cargar_historico
  tests/                       test_engine, test_api (sin base), test_db (TEST_DATABASE_URL), test_datos_reales (CONCILIADOR_DATOS)
db/migrations/                 001_init.sql (tablas + RLS), 002_storage_bucket.sql
db/test_stubs.sql              imita auth/storage de Supabase para testear en Postgres común
docs/plan.md                   etapas y checklist
docs/supabase.md               cómo conectar el proyecto a Supabase en la nube
docs/logica-conciliacion.md    reglas, formato de archivos, resultados reales y hallazgos
docs/modelo-datos.md           tablas, principios y reglas de alertas
docs/diseno/                   maqueta aprobada (tablero.html) + tokens de estilo y bloques
frontend/                      vacío: crear con Vite (etapa 4)
```

## API (etapa 3)
| Método y ruta | Qué hace |
|---|---|
| `POST /conciliaciones/preview` (+ `/excepciones.xlsx`) | Concilia sin guardar |
| `POST /conciliaciones` | Multipart `archivo_mp`, `archivo_bc`, `periodo?` (AAAA-MM), `tolerancia?`, `reemplazar?`. 201 / 409 / 422 |
| `GET /conciliaciones` | Histórico, mes más nuevo primero |
| `GET /conciliaciones/{id}` | Detalle + `por_negocio` |
| `GET /conciliaciones/{id}/excepciones?tipo=` | Excepciones del mes |
| `GET /conciliaciones/{id}/excepciones.xlsx` | Excel para reclamar |
| `PATCH /conciliaciones/{id}` | `{"estado": "Revisar" / "Reclamado" / "Conciliado"}` |
| `PATCH /excepciones/{id}` | `{"estado_reclamo": ..., "nota": ...}` |

## Comandos
```bash
cd backend
python -m venv .venv && .venv\Scripts\activate     # Windows
pip install -r requirements.txt
python -m pytest -q                                   # sin variables: corren los tests sin base
# .env en la raíz: CONCILIADOR_DATOS (tests con reportes reales), TEST_DATABASE_URL (tests de base)
uvicorn app.main:app --reload                         # API en http://localhost:8000/docs
python -m scripts.aplicar_migraciones [--ver]
python -m scripts.crear_sucursal "Nombre"
python -m scripts.cargar_historico [--reemplazar] [--mes AAAA-MM MP.xlsx BC.xlsx]
python -m scripts.conciliar_cli "<PROCESADOR MP>.xlsx" "<REPORTE BC>.xlsx" --excel excepciones.xlsx
```

## Reglas para trabajar en este repo
- **Nunca** commitear reportes reales (.xlsx/.csv): tienen DNI, emails y teléfonos de socios. Ya están en `.gitignore`.
  Los reportes reales están en `C:\DEV\sp_conciliacion` (fuera del repo).
- Los tests de `test_datos_reales.py` son la red de seguridad: si cambiás el motor, tienen que seguir dando
  los números de `docs/logica-conciliacion.md` (nov: 13 faltantes / 33 alertas / $328.090; oct: 0 / 39 / $363.910).
- El motor no debe depender de la base ni de HTTP: mantenerlo como funciones puras.
- Toda consulta nueva va en `app/db/repositorio.py` y filtra por `sucursal_id` (el backend saltea RLS).
- `TEST_DATABASE_URL` debe ser una base vacía y descartable: los tests borran todo. Nunca la de Supabase.
- Cambios de esquema: nueva migración numerada en `db/migrations/` (nunca editar una ya aplicada).
- Textos de la interfaz en español rioplatense con voseo ("Cargá", "Arrastrá"). Números en formato es-AR.
- El frontend sigue `docs/diseno/` (estructura de bloques, colores, tipografías). No inventar otro estilo.
- Columnas de los reportes se referencian por **nombre**, nunca por letra.

## Estado actual
Etapas 1, 2 y 3 terminadas. Supabase en la nube conectado: proyecto `sp_conciliaciones` (plan gratuito, región
sa-east-1, conexión por Session pooler), con tablas, una sucursal y el histórico de oct y nov 2026 cargado
(datos y Excel originales en Storage). Siguiente: etapa 4 (frontend).

Lecciones de la puesta en marcha:
- La conexión directa `db.<ref>.supabase.co` es solo IPv6 y no resuelve en redes IPv4: usar siempre el Session pooler.
- En `DATABASE_URL` va la contraseña de la BASE (no la de la cuenta), sin corchetes y solo con letras y números.
- `SUPABASE_SERVICE_ROLE_KEY` = secret key `sb_secret_...`. Si falta, `cargar_historico` avisa y no sube los Excel.

## Preguntas abiertas
- ¿Las otras sucursales reciben su propio Reporte BC o todas sacan el mismo reporte general? (El de nov trae varios negocios mezclados.) Define si una "sucursal" del sistema equivale a un "Negocio" del reporte.
- Faltantes de Banco Nación en nov 2026: confirmar con Sport Club por qué no figuran en el Reporte BC.
