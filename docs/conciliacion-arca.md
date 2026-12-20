# Conciliación MP vs ARCA

Segunda conciliación de la app: cobros de **Mercado Pago** contra las **facturas emitidas en ARCA**
("Mis Comprobantes Emitidos"). Tab "MP vs ARCA" del tablero.

**Estado (dic 2026): primera parte hecha.** El cruce (`backend/app/conciliacion/arca.py`) y el tab funcionan, pero el
resultado **no se guarda**: las reglas están probadas solo con facturas inventadas. Con los archivos reales hay que
validarlas, fijarlas como test de regresión y recién ahí agregar tablas, histórico, reclamos y alertas.

**Cómo se usa:** se elige un mes ya cargado en MP vs Reporte BC y se sube solo el archivo de ARCA. MP y BC se toman de los
originales guardados en Storage. El Reporte BC sirve para explicar las facturas que no son del archivo MP: trae los cobros
en efectivo y los de MP con comisión de cadena.

## Pregunta que responde
**¿Cada cobro de Mercado Pago tiene su factura?** Un cobro sin factura es un ingreso sin facturar: es el
hallazgo grave. La dirección inversa (facturas sin cobro en MP) es informativa (ver "Efectivo y cobros adicionales").

## Cómo se factura (instructivo de Asociate, el sistema de Sport Club)
- Las facturas se emiten **automáticamente a las 24 h** de realizado el pago y se envían al mail del socio.
  → Una factura por cobro; se espera que lleve el **DNI del socio** (confirmar con un export real).
- También se facturan las membresías en **efectivo** y los **cobros adicionales**; Asociate los toma siempre
  como pago externo (efectivo), aunque el modo de pago informado diga otra cosa.

## Archivo de ARCA: "Mis Comprobantes Emitidos" (.xlsx)
Lo exporta quien tiene la clave fiscal del CUIT que factura, desde el servicio "Mis Comprobantes" de ARCA.
Formato: fila 1 = título ("Mis Comprobantes Emitidos - CUIT <cuit>"), **fila 2 = encabezados**, datos desde la fila 3.
El CUIT se puede leer del título.

| Columna | Uso |
|---|---|
| `Fecha` | Fecha de emisión. Se compara con la `Fecha de Aprobación` del cobro de MP |
| `Tipo` | Factura / Nota de Crédito / Nota de Débito (y letra). Las notas de crédito restan |
| `Punto de Venta`, `Número Desde` | Identifican la factura en el reclamo |
| `Número Hasta` | Si ≠ `Número Desde`, es un comprobante agrupado: no se cruza uno a uno |
| `Cód. Autorización` | CAE: clave única de la factura |
| `Tipo Doc. Receptor`, `Nro. Doc. Receptor` | Documento del socio (DNI). Tipo 99 / Nro 0 = consumidor final sin identificar |
| `Denominación Receptor` | Nombre del socio. **No se guarda** (minimizar datos personales; alcanza el DNI) |
| `Moneda`, `Tipo Cambio` | Se espera ARS. Otra moneda → excepción |
| `Imp. Total` | Importe facturado. Se compara con `Precio Final` del cobro de MP (confirmar) |
| Columnas de neto e IVA | No se usan en el cruce; se pueden mostrar en el detalle |

## Reglas del cruce
Sin ID común entre MP y ARCA: se empareja por datos. Cada factura y cada cobro se usan una sola vez. "Coincide" = mismo DNI
(de un CUIT/CUIL se toma el DNI que contiene) e importe = `Precio Final` al centavo. "En término" = factura 0 a 3 días después
de la aprobación; "con demora" = 4 a 30. Con varios candidatos gana la fecha más cercana. Orden:

1. Nota de crédito ↔ factura anterior que coincide → la anula.
2. En término: archivo MP → efectivo del BC → otros cobros de MP del BC.
3. Con demora: en el mismo orden.
4. Mismo DNI y en término, distinto importe → diferencia.
5. Factura **sin documento** ↔ cobro MP por importe, en término → emparejado por importe.

| Estado | Qué es | Gravedad |
|---|---|---|
| Con factura | Cobro de MP facturado en término | — |
| **Cobro sin factura** | Ingreso sin facturar | **Grave** |
| Pendiente de factura | El archivo de ARCA termina antes de que venza su plazo de 3 días | Exportar de nuevo, hasta el día 5 |
| Facturado con demora · Diferencia de importe | | Revisar |
| Emparejado por importe | Factura sin DNI: no se sabe con certeza de qué cobro es | Menos confiable |
| Factura en efectivo · Factura de otro cobro de MP | Explicadas por el Reporte BC | Normal |
| Factura sin explicar | Sin cobro en MP ni en BC | Revisar |
| Factura de posible mes anterior | De los primeros 3 días del mes | Informativo |
| Comprobante a revisar | Agrupado, en otra moneda o nota de débito | A mano |
| Nota de crédito · Factura anulada | | Informativo |

Los cobros de precio 0 no se facturan: quedan afuera. Las facturas de otros meses sin pareja se ignoran.

**Prueba con facturas inventadas sobre los cobros reales de nov 2026** (17 mil facturas): con DNI encontró exactamente los
50 cobros sin factura plantados. Con 200 facturas sin DNI, la cantidad fue aproximada (54) pero la mitad de los cobros
señalados eran otros del mismo importe. **Si las facturas reales no traen DNI, el cruce uno a uno no sirve** (pregunta 4).

## Bordes a contemplar
- **Fin de mes**: los cobros de los últimos días del mes se facturan el mes siguiente (24 h después).
  El export de ARCA para conciliar el mes M debe llegar **hasta el día 3 (o más) del mes M+1**.
  La app debe avisar si el export no cubre esos días, en vez de marcar esos cobros como "sin factura".
  Las facturas de los primeros días de M que corresponden a cobros de M−1 no son "sin cobro": se ignoran o se
  marcan como "corresponde al mes anterior".
- **Efectivo y cobros adicionales**: en nov 2026 el Reporte BC tenía 7.535 cobros en efectivo. Si se facturan,
  habrá miles de facturas sin cobro en MP y es **normal**. Se muestran agrupadas con su total, no como errores.
  Se explican una por una contra los cobros `Efectivo` del Reporte BC del mismo mes.
- **Notas de crédito**: devoluciones o anulaciones. Restan; si anulan una factura emparejada, el cobro queda sin factura.

## Segunda parte: guardar (pendiente, con archivos reales)
- **Base de datos** — migración nueva (004 o la que siga):
  - `conciliaciones.tipo text not null default 'mp_bc' check (tipo in ('mp_bc','mp_arca'))`; las filas
    existentes quedan como `mp_bc`.
  - La unicidad pasa de `(sucursal_id, periodo)` a `(sucursal_id, periodo, tipo)`.
  - Ampliar el `check` de `excepciones.tipo` con los estados nuevos y agregar columnas opcionales de factura
    (`cuit_emisor`, `cbte_tipo`, `punto_venta`, `cbte_numero`, `cae`, `fecha_factura`, `importe_factura`).
  - Los totales específicos de ARCA (facturado, notas de crédito, sin cobro MP) pueden ir en columnas nuevas
    o en un `jsonb` `totales_extra`; decidir al implementar.
- **Motor**: `engine.py` (MP vs BC) no se toca.
- **Storage**: guardar también el export de ARCA, en la carpeta del mes.
- **Pantalla**: histórico, reclamos y notas en el tab; mostrarlo también al rol consulta (hoy no lo ve).
- **Alertas**: reglas propias más adelante (ej. "cobros sin factura" por encima de un piso), con la misma tabla.

## Integración con ARCA: decisión
**Se sube el Excel exportado de Mis Comprobantes** (mismo flujo que MP y BC).
- No requiere certificado digital ni clave fiscal del cliente, y sirve sin importar cómo se factura.
- Alternativa futura ("versión automática"): web service de ARCA WSFEv1. No tiene un método para listar lo
  emitido: habría que pedir `FECompUltimoAutorizado` y luego `FECompConsultar` comprobante por comprobante
  (miles por mes), con un certificado del CUIT que factura. Solo para clientes que deleguen ese acceso.
- **No** automatizar la descarga de Mis Comprobantes entrando con la clave fiscal del cliente: frágil y riesgoso.

## Preguntas abiertas (resolver antes de construir)
1. **¿Qué CUIT factura?** ¿Cada sede con su CUIT o Sport Club Cadena factura todo? Define contra qué cobros de
   MP se compara cada export (en nov muchos cobros figuraban con `Negocio` = "Sportclub Cadena" aunque los
   vendiera otra sede).
2. **¿Qué archivo de MP?** El PROCESADOR actual es solo "comisión de cadena 0". Para ARCA hacen falta **todos**
   los cobros de MP del CUIT que factura: ¿hay un reporte completo de la cuenta de MP o un PROCESADOR con todas
   las comisiones?
3. **¿El importe facturado es el `Precio Final`?** (Lo que pagó el socio; no el `Monto recibido`, que ya tiene
   descontadas comisiones e impuestos de MP.)
4. **¿Las facturas llevan el DNI del socio?** Si salen a consumidor final sin documento, el cruce uno a uno no
   es posible y queda solo la comparación por importe y totales diarios.

## Para validar con datos reales
Pedir de **una sede que facture**, del mismo mes: el export de Mis Comprobantes (del día 1 del mes al día 5 del
mes siguiente) y el archivo de MP correspondiente. Con eso: contar cuántos cobros emparejan en la pasada 1,
cuántas facturas sin cobro hay y si se explican por efectivo, y fijar los resultados como test de regresión
(igual que `test_datos_reales.py`).
