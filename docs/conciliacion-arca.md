# Conciliación MP vs ARCA (diseño, no implementado)

Segunda conciliación de la app: cobros de **Mercado Pago** contra las **facturas emitidas en ARCA**
("Mis Comprobantes Emitidos"). Es **independiente** de MP vs Reporte BC: cada conciliación tiene a MP como
base y el usuario elige cuál hacer. Nunca se cruzan las tres fuentes a la vez.

Estado: diseño validado solo con las **columnas** del export de ARCA (un export vacío). Falta probarlo con
archivos reales de una sede que facture. Ver "Preguntas abiertas" al final: hay que resolverlas antes de construir.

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

## Reglas del cruce (propuesta)
Sin ID común entre MP y ARCA: se empareja por datos. Cada factura y cada cobro se usan una sola vez.

1. **Pasada 1, segura**: mismo DNI (`Nro. Doc. Receptor` = `DNI del Socio`) + `Imp. Total` = `Precio Final`
   (tolerancia $0,01) + factura entre **0 y 3 días** después de la aprobación del cobro.
   Si hay varios candidatos, el de fecha más cercana.
2. **Pasada 2, por importe**: facturas sin DNI (tipo 99) con mismo importe y fecha en la ventana.
   Se marcan como **"Emparejado por importe"** (confiabilidad menor; el reporte lo distingue).
3. **Pasada 3, totales diarios**: lo que quede sin emparejar se compara como suma por día, para saber si
   falta facturar plata aunque no se pueda decir qué cobro exacto es.

### Resultados
| Estado | Dirección | Gravedad |
|---|---|---|
| OK | MP → ARCA | — |
| Emparejado por importe | MP → ARCA | Revisar si se quiere |
| **Cobro sin factura** | MP → ARCA | **Grave**: ingreso sin facturar |
| Diferencia de importe | MP → ARCA | Mismo DNI y fecha, distinto monto |
| Facturado con demora | MP → ARCA | Factura > 3 días después del cobro |
| Factura sin cobro MP | ARCA → MP | **Informativo**: probablemente efectivo o cobro adicional |
| Comprobante agrupado / moneda extranjera | ARCA | Revisar a mano |
| Nota de crédito | ARCA | Se muestra aparte y resta del total facturado |

## Bordes a contemplar
- **Fin de mes**: los cobros de los últimos días del mes se facturan el mes siguiente (24 h después).
  El export de ARCA para conciliar el mes M debe llegar **hasta el día 3 (o más) del mes M+1**.
  La app debe avisar si el export no cubre esos días, en vez de marcar esos cobros como "sin factura".
  Las facturas de los primeros días de M que corresponden a cobros de M−1 no son "sin cobro": se ignoran o se
  marcan como "corresponde al mes anterior".
- **Efectivo y cobros adicionales**: en nov 2026 el Reporte BC tenía 7.535 cobros en efectivo. Si se facturan,
  habrá miles de facturas sin cobro en MP y es **normal**. Se muestran agrupadas con su total, no como errores.
  (Opcional a futuro: explicarlas una por una contra los cobros "Efectivo" del Reporte BC del mismo mes.)
- **Notas de crédito**: devoluciones o anulaciones. Restan; si anulan una factura emparejada, el cobro queda sin factura.

## Integración con lo que ya existe (sin romper MP vs BC)
- **Base de datos** — migración `003`:
  - `conciliaciones.tipo text not null default 'mp_bc' check (tipo in ('mp_bc','mp_arca'))`; las filas
    existentes quedan como `mp_bc`.
  - La unicidad pasa de `(sucursal_id, periodo)` a `(sucursal_id, periodo, tipo)`.
  - Ampliar el `check` de `excepciones.tipo` con los estados nuevos y agregar columnas opcionales de factura
    (`cuit_emisor`, `cbte_tipo`, `punto_venta`, `cbte_numero`, `cae`, `fecha_factura`, `importe_factura`).
  - Los totales específicos de ARCA (facturado, notas de crédito, sin cobro MP) pueden ir en columnas nuevas
    o en un `jsonb` `totales_extra`; decidir al implementar.
- **Motor**: módulo nuevo `app/conciliacion/arca.py` (funciones puras, con tests). `engine.py` (MP vs BC)
  **no se toca**: sus tests de regresión de oct/nov 2026 tienen que seguir pasando. Lo común (leer el archivo MP,
  tolerancia, detección de periodo) se mueve a un módulo compartido solo si hace falta, sin cambiar resultados.
- **API**: `POST /conciliaciones` suma el campo `tipo` (default `mp_bc`); la segunda zona de archivo recibe el
  REPORTE BC o Mis Comprobantes según el tipo. `GET /conciliaciones?tipo=`.
- **Storage**: ruta `<sucursal>/<AAAA-MM>/<tipo>/...`.
- **Pantalla**: selector arriba **"MP vs Reporte BC | MP vs ARCA"**. Mismo diseño de bloques
  (`docs/diseno/`); cambian el texto de la segunda zona de carga, las tarjetas de indicadores y los tipos de
  excepción. Histórico y gráfico filtrados por tipo.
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
