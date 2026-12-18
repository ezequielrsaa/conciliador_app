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
| `usuarios` | Usuario de Supabase Auth | `id` → `auth.users` | `rol`: `admin`, `carga` (sube reportes, cambia estados), `consulta` (solo mira) |
| `conciliaciones` | Sucursal y mes | `unique(sucursal_id, periodo)` | Totales MP y BC, conteos por estado, exceso de comisión, `estado` (Revisar / Reclamado / Conciliado), archivos y hash |
| `resumen_negocio` | Conciliación y negocio | `(conciliacion_id, negocio)` | Cantidades y montos por estado. Alimenta el gráfico "por negocio" y las alertas |
| `excepciones` | Caso a revisar | `unique(conciliacion_id, tipo, id_boleta)` | Tipo, IDs, DNI, negocio, importes, diferencias, `estado_reclamo` (Pendiente / Reclamado / Resuelto / Descartado), `nota` |
| `alertas` | Anomalía detectada | `id` | `regla`, `negocio`, `mensaje` legible, `datos` jsonb |

## Reglas de alertas (etapa 5, a implementar)
Comparan el mes contra el histórico de la misma sucursal:
- **Negocio con faltantes nuevos**: una sede (`negocio_vendedor` de las excepciones "Falta en BC"; si viene vacío, `negocio`) con faltantes en el mes que no tuvo faltantes en los 12 meses anteriores (ej. Banco Nación en nov 2026). **No** usar `resumen_negocio.falta_en_bc_cantidad`: agrupa por `Negocio` (ver decisión en `CLAUDE.md`). Agrupar con `app/conciliacion/sedes.py` (`faltantes_por_sede`).
- **Faltantes fuera de rango**: monto faltante > promedio + 2 desvíos de los meses anteriores.
- **Comisión persistente**: negocio con alertas de comisión N meses seguidos (ej. Chango Más Talleres).
- **Volumen atípico**: cantidad de cobros MP ±10 % vs promedio de los últimos 6 meses.
Con pocos meses de historia, las reglas que necesitan promedio no se disparan (mínimo 3 meses).
