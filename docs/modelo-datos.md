# Modelo de datos

PostgreSQL en Supabase (decisión: relacional, no Mongo — ver CLAUDE.md). Borrador ejecutable en
`db/migrations/001_init.sql`.

## Principios
- **Multi-sucursal**: toda tabla de negocio tiene `sucursal_id`; Row Level Security limita cada usuario a su sucursal.
- **Se guardan resúmenes y excepciones**, no los ~126 mil registros de cada reporte. Los .xlsx originales pueden ir a Supabase Storage (`reportes/<sucursal>/<AAAA-MM>/`) para auditoría.
- **Datos personales mínimos**: solo DNI e IDs. Nada de email ni teléfono.
- **Carga atómica**: cargar un mes es una transacción (conciliación + resumen + excepciones + alertas) o nada.
- El `sha256` de cada archivo evita cargar dos veces el mismo reporte.

## Tablas

| Tabla | Una fila por | Claves | Notas |
|---|---|---|---|
| `sucursales` | Cliente / sucursal | `id` | Cada sucursal que compra la app |
| `usuarios` | Usuario de Supabase Auth | `id` → `auth.users` | `rol`: `admin`, `carga` (sube reportes, cambia estados), `consulta` (solo mira). `email` (para mostrar) y `activo`: la baja desactiva, no borra, para conservar la auditoría |
| `conciliaciones` | Sucursal y mes | `unique(sucursal_id, periodo)` | Totales MP y BC, conteos por estado, exceso de comisión, `estado` (Revisar / Reclamado / Conciliado), archivos y hash |
| `resumen_negocio` | Conciliación y negocio | `(conciliacion_id, negocio)` | Cantidades y montos por estado. Alimenta el gráfico "por negocio" y las alertas |
| `excepciones` | Caso a revisar | `unique(conciliacion_id, tipo, id_boleta)` | Tipo, IDs, DNI, negocio, importes, diferencias, `estado_reclamo` (Pendiente / Reclamado / Resuelto / Descartado), `nota` |
| `alertas` | Anomalía detectada | `id` | `regla`, `negocio`, `mensaje` legible, `datos` jsonb |

**Auditoría:** `conciliaciones.cargado_por`; `actualizado_por` y `actualizado_en` en `conciliaciones` y `excepciones`
guardan quién hizo el **último** cambio (no hay historial de cambios). Reemplazar un mes borra sus excepciones, con sus
reclamos y notas.

## Reglas de alertas (etapa 5)
Implementadas en `backend/app/alertas.py` (funciones puras, tests en `tests/test_alertas.py`). Se generan al guardar
cada conciliación, en la misma transacción, para el mes guardado **y los posteriores** (que lo usan como historia).
Comparan el mes contra los meses **estrictamente anteriores** de la misma sucursal, leyendo solo la base.
`python -m scripts.recalcular_alertas` las regenera para el histórico.

| `regla` | Agrupa por | Se dispara si | Historia mínima |
|---|---|---|---|
| `faltantes_sede_nueva` | sede (`negocio_vendedor` de las excepciones "Falta en BC"; si viene vacío, `negocio`), con `app/conciliacion/sedes.py`. **No** `resumen_negocio` (agrupa por `Negocio`) | la sede tiene faltantes este mes y ninguno en los 12 meses calendario anteriores | 1 mes previo |
| `faltantes_fuera_de_rango` | sucursal | monto "Falta en BC" (precio final) > promedio + 2 desvíos (poblacional) de los 12 meses anteriores | 3 meses previos **y** al menos uno con faltantes (si no, ya avisa `faltantes_sede_nueva`) |
| `comision_persistente` | `Negocio` (`resumen_negocio.alerta_comision_cantidad > 0`) | exceso de comisión **2** o más meses calendario seguidos, incluido el actual (un mes sin cargar corta la racha) | 1 mes previo |
| `volumen_atipico` | sucursal | cobros MP se apartan ≥ 10 % del promedio de los 6 meses anteriores | 3 meses previos |

Umbrales en constantes al principio de `app/alertas.py`. `negocio` es null en las reglas por sucursal; el
frontend les pone un título ("Cobros de MP", "Faltantes del mes"). `datos` (jsonb) guarda los números de cada regla.
Orden en pantalla = orden de las reglas (`creado_en = clock_timestamp()` al insertar).
