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
| Login | Supabase Auth, email y contraseña. El token solo dice quién es; **sucursal, rol y `activo` se leen de `usuarios` en cada pedido**. `SUCURSAL_ID` queda solo para los scripts | Una baja o cambio de rol rige al instante, sin esperar a que venza el token |
| Permisos | Ver y descargar: todos. Cargar, estados y notas: `carga` y `admin`. Usuarios: `admin`. Los controla la API (`get_usuario`, `puede_cargar`, `es_admin`); el frontend solo oculta | El backend saltea RLS |
| Escritura en la base | Solo por el backend: `anon` y `authenticated` no pueden escribir (migración 003). Una tabla nueva nace sin permisos: darle `grant select` y RLS en su migración si hace falta | Por la API REST de Supabase, `carga` podía cambiar importes sin auditoría |
| MP vs ARCA | Tab propio. Se sube **solo el archivo de ARCA**; MP y BC salen de los originales en Storage. Sin ID común: cruza por DNI + importe + fecha, y el Reporte BC explica las facturas en efectivo. **Por ahora no guarda nada** | Las reglas no están validadas con facturas reales; guardar ahora sería rehacer tablas |
| Producción | Recién después de la etapa 8 (ARCA). Backend en Render, ≥ 1 GB de RAM | Decisión del desarrollador (dic 2026) |
| Usuarios | Los crea el admin con contraseña provisoria. Baja = `activo = false`, nunca borrar. Siempre queda un admin activo | La auditoría referencia al usuario. Mails de recuperación: etapa 7 |
| Config del frontend | `frontend/.env.local` (`VITE_API_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`), no el `.env` de la raíz | Lo `VITE_*` queda público en el navegador; el `.env` raíz tiene secretos |
| Gráficos | Recharts para barras apiladas por mes; barras por negocio con CSS | Como la maqueta; sin otra dependencia |
| Montos de faltantes en el tablero | **Precio final** (desde `excepciones`); monto conciliado en **monto recibido** (desde `resumen_negocio`) | Así los informa la maqueta aprobada (nov: $765.800; en recibido serían $719.125,89) |
| Por qué negocio se muestra cada cosa | **Faltantes** (Falta en BC / Falta en archivo MP) → por `negocio_vendedor` (la sede que vendió y cobró; si viene vacío, `negocio`), agrupando `excepciones`. **Exceso de comisión** → por `Negocio` (`resumen_negocio`). La alerta de etapa 5 "negocio con faltantes nuevos" también usa `negocio_vendedor` | La regla de sede está **en los dos lados**: `backend/app/conciliacion/sedes.py` (alertas, se graban al guardar) y `frontend/src/lib/sedes.ts` (solo interfaz). **Si cambia, cambiarla en ambos** (y sus tests). El motor y `resumen_negocio` siguen agrupando por `Negocio` (no se tocan). En nov, por `Negocio` los 13 faltantes caen en 2 negocios; por `negocio_vendedor` son todos de Banco Nación |
| Alertas automáticas | Reglas puras en `app/alertas.py`; se recalculan al guardar un mes **para ese mes y los posteriores**, en la misma transacción, leyendo solo la base. Comisión persistente con N = 2 meses; reglas con promedio piden 3 meses previos | Un mes reemplazado o cargado fuera de orden no deja alertas viejas en los meses siguientes. Mismo camino sirve para recalcular el histórico sin Excel |

## Estructura
```
backend/
  app/conciliacion/engine.py   motor (funciones puras, sin DB) ← validado con datos reales
  app/alertas.py              reglas de alertas automáticas (funciones puras; umbrales en constantes)
  app/conciliacion/arca.py     cruce MP vs facturas de ARCA (funciones puras; reglas sin validar con datos reales)
  app/conciliacion/sedes.py    regla de sede de los faltantes (negocio_vendedor → negocio). Misma regla en frontend/src/lib/sedes.ts
  app/db/repositorio.py        TODA la SQL (psycopg). Filtra siempre por sucursal_id
  app/servicios.py             casos de uso (cargar_conciliacion) usados por API y scripts
  app/auth.py                  valida el JWT de Supabase (ES256, claves públicas del proyecto)
  app/usuarios_auth.py         cuentas en Supabase Auth (API de administración); versión falsa para tests
  app/storage.py               subida de originales a Supabase Storage (StorageNulo en dev/tests)
  app/config.py                variables de entorno (lee ../.env)
  app/main.py                  API FastAPI
  scripts/                     conciliar_cli, aplicar_migraciones, crear_sucursal, crear_usuario, cargar_historico, recalcular_alertas
  tests/                       test_engine, test_arca, test_sedes, test_alertas, test_api, test_auth (sin base), test_db (TEST_DATABASE_URL), test_datos_reales (CONCILIADOR_DATOS)
db/migrations/                 001_init.sql (tablas + RLS), 002_storage_bucket.sql, 003_usuarios_auditoria.sql
db/test_stubs.sql              imita auth/storage de Supabase para testear en Postgres común
docs/plan.md                   etapas y checklist
docs/supabase.md               cómo conectar el proyecto a Supabase en la nube
docs/conciliacion-arca.md      2ª conciliación (MP vs facturas de ARCA), etapa 8: reglas, estado y preguntas abiertas
docs/logica-conciliacion.md    reglas, formato de archivos, resultados reales y hallazgos
docs/modelo-datos.md           tablas, principios y reglas de alertas
docs/diseno/                   maqueta aprobada: tablero.html, capturas tablero.png y tablero-celular.png, tokens y bloques
frontend/                      React + Vite + TS: src/api (cliente), src/componentes (bloques 1–8), src/lib/formato.ts (es-AR)
```

## API
Todo salvo `/health` pide `Authorization: Bearer <token>`: 401 sin sesión válida, 403 sin permiso o dado de baja.

| Método y ruta | Qué hace |
|---|---|
| `POST /conciliaciones/preview` (+ `/excepciones.xlsx`) | Concilia sin guardar |
| `POST /conciliaciones` | Multipart `archivo_mp`, `archivo_bc`, `periodo?` (AAAA-MM), `tolerancia?`, `reemplazar?`. 201 / 409 / 422 |
| `GET /conciliaciones` | Histórico, mes más nuevo primero. Incluye `falta_en_bc_monto`, `falta_en_mp_monto` (precio final) y `monto_conciliado` |
| `GET /conciliaciones/{id}` | Detalle + `por_negocio` + `alertas` |
| `GET /conciliaciones/{id}/excepciones?tipo=` | Excepciones del mes |
| `GET /conciliaciones/{id}/excepciones.xlsx` | Excel para reclamar |
| `PATCH /conciliaciones/{id}` | `{"estado": "Revisar" / "Reclamado" / "Conciliado"}` |
| `PATCH /excepciones/{id}` | `{"estado_reclamo": ..., "nota": ...}` |
| `POST /conciliaciones/{id}/arca` (+ `/excepciones.xlsx`) | Multipart `archivo_arca`. Cruza el mes contra ARCA sin guardar (admin y carga). 409 si faltan los originales en Storage |
| `GET /yo` | Usuario logueado, con sucursal y rol |
| `GET /usuarios`, `POST /usuarios` | Usuarios de la sucursal; alta con contraseña provisoria (admin) |
| `PATCH /usuarios/{id}`, `POST /usuarios/{id}/password` | `{"rol", "activo"}`; contraseña provisoria nueva (admin) |

## Comandos
```bash
cd backend
python -m venv .venv && .venv\Scripts\activate     # Windows
pip install -r requirements.txt
python -m pytest -q                                   # sin variables: corren los tests sin base
# .env en la raíz: CONCILIADOR_DATOS (tests con reportes reales), TEST_DATABASE_URL (tests de base)
uvicorn app.main:app --reload                         # API en http://localhost:8000/docs
cd ../frontend && npm install && npm run dev          # tablero en http://localhost:5173 (copiar .env.example a .env.local)
python -m scripts.aplicar_migraciones [--ver]
python -m scripts.crear_sucursal "Nombre"
python -m scripts.crear_usuario email "Nombre"         # primer admin de SUCURSAL_ID; pide la contraseña
python -m scripts.cargar_historico [--reemplazar] [--mes AAAA-MM MP.xlsx BC.xlsx]
python -m scripts.recalcular_alertas [--desde AAAA-MM]    # regenera alertas desde la base (escribe solo en `alertas`)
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
  Mirar `docs/diseno/tablero.png` antes de empezar y comparar el resultado contra esa captura.
- Columnas de los reportes se referencian por **nombre**, nunca por letra.

## Estado actual
Etapas 1 a 6 terminadas. Login activo en Supabase (migración 003 aplicada, registro público desactivado, un admin).
Etapa 8 (ARCA): cruce y tab hechos, sin guardar. **Próximo paso: validar con archivos reales** y recién ahí guardar. La 7 (producción) va después. Supabase en la nube conectado: proyecto `sp_conciliaciones` (plan gratuito, región
sa-east-1, conexión por Session pooler), con tablas, una sucursal y el histórico de oct y nov 2026 cargado
(datos y Excel originales en Storage). Etapa 4 terminada: tablero (bloques 1–7), vista de excepciones (bloque 8, no estaba en la maqueta)
y carga de meses desde el navegador, con datos reales.
Etapa 5 terminada: alertas generadas al guardar y recalculadas en Supabase (nov 2026: 5 alertas).

Lecciones de la puesta en marcha:
- La conexión directa `db.<ref>.supabase.co` es solo IPv6 y no resuelve en redes IPv4: usar siempre el Session pooler.
- En `DATABASE_URL` va la contraseña de la BASE (no la de la cuenta), sin corchetes y solo con letras y números.
- `SUPABASE_SERVICE_ROLE_KEY` = secret key `sb_secret_...`. Si falta, `cargar_historico` avisa y no sube los Excel.
- Tests de base: Postgres descartable en Docker en el puerto **5544** (el 5433 lo usa un PostgreSQL de Windows).

## Preguntas abiertas
- ¿Las otras sucursales reciben su propio Reporte BC o todas sacan el mismo reporte general? (El de nov trae varios negocios mezclados.) Define si una "sucursal" del sistema equivale a un "Negocio" del reporte.
- Faltantes de Banco Nación en nov 2026: confirmar con Sport Club por qué no figuran en el Reporte BC.
- Confirmar con Sport Club que `Negocio vendedor` es la sede responsable del cobro (base de cómo se muestran los faltantes).
- Conciliación MP vs ARCA (etapa 8): 4 preguntas abiertas al final de `docs/conciliacion-arca.md`. No guardar resultados en la base hasta resolverlas y validar con archivos reales.
