# Lógica de la conciliación

Implementada en `backend/app/conciliacion/engine.py`. Es la misma lógica de la plantilla Excel
(`CONCILIACION MP vs BC MM-AAAA.xlsx`) que se validó a mano con octubre y noviembre 2026.

## Archivos de entrada

| Archivo | Origen | Contenido |
|---|---|---|
| `PROCESADOR MP COMISION CADENA 0 MM-AAAA.xlsx` | Mercado Pago | Cobros aprobados por MP con comisión de cadena 0 (~13–15 mil filas/mes) |
| `REPORTE BC MM-AAAA.xlsx` | Sistema de Sport Club | Todos los cobros aprobados del mes: MercadoPago y Efectivo (~126 mil filas/mes) |

Formato común: encabezados en la **fila 3**, datos desde la fila 4, 33 columnas (A–AG), una hoja.
El motor busca la fila de encabezados en las primeras 15 filas y valida columnas por **nombre**.

Columnas usadas: `Id de la Boleta` (B, clave), `ID del pago` (L), `Procesador` (M), `Precio Final` (R),
`Comision mp` (S), `Impuestos mp` (T), `Comisión de cadena` (U), `Monto recibido` (W), `Negocio`,
`Negocio vendedor`, `DNI del Socio`, fechas y `Nombre del Plan`.

Particularidades vistas en los datos reales:
- `Id de la Boleta` es única en ambos archivos. `ID del pago` NO es única en BC (los cobros en efectivo tienen `11`).
- `Comisión original de cadena` puede venir como texto `n/a`.
- El archivo MP trae en la fila 2 una fórmula `=+SUM(U4:U…)`; se ignora.
- Todos los registros vienen con estado `aprobado`; no hay rechazados.

## Reglas

1. **MP → BC** (cada cobro del archivo MP, buscado por `Id de la Boleta` en BC):
   - No está → **Falta en BC**.
   - Está y alguna diferencia de `Precio Final`, `Monto recibido` o `Comisión de cadena` supera la tolerancia → **Diferencia de importe**.
   - Si no → **OK**.
2. **BC → MP**: los cobros de BC con `Procesador = MercadoPago` y `Comisión de cadena = 0` deben estar en MP. Si no → **Falta en archivo MP**.
3. **Alerta de comisión**: cobros de BC con `Procesador = MercadoPago` y `Comisión de cadena > Precio Final` → **Comisión cadena > Precio final**. `exceso_comision = Comisión de cadena − Precio Final`.
   (Es el mismo control que hacía la empleada a mano en "DIFERENCIA MP CON RTE BC".)
4. Tolerancia por defecto: **$0,01**.

## Resultados reales (tests de regresión en `backend/tests/test_datos_reales.py`)

| | Octubre 2026 | Noviembre 2026 |
|---|---|---|
| Cobros archivo MP | 13.588 | 14.461 |
| Cobros BC (MP, cadena 0) | 13.588 | 14.448 |
| OK | 13.588 | 14.448 |
| Diferencia de importe | 0 | 0 |
| Falta en BC | 0 | **13** ($765.800 precio final · $719.125,89 recibido) |
| Falta en archivo MP | 0 | 0 |
| Alertas de comisión | 39 | 33 |
| Exceso de comisión | $363.910 | $328.090 |

Hallazgos:
- **Nov: los 13 faltantes son todos de "SportClub Banco Nación"**, aprobados en noviembre, 12 con boleta generada a fines de octubre. No están en el Reporte BC de octubre ni de noviembre (ni por boleta, ni por ID de pago). Hipótesis no confirmada: el sistema de Sport Club filtra ese negocio por fecha de emisión.
- **Alertas**: casi todas de Chango Más Talleres (planes de empleados de $15–$40 con comisión de $8.850–$10.900). También Villanueva, Platense, Pacheco, La Barraca y Uno.
- **Auditoría de la empleada**: nov coincide 33/33. Oct ella tiene 38 y el sistema 39: le faltó el ID de pago 181515089909 (DNI 43232943, $40, comisión $10.900, exceso $10.860); ese socio tiene dos cobros en octubre y ella cargó solo el del 27/10.
