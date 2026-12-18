# Diseño del tablero

`tablero.html` es la maqueta aprobada por el cliente (abrirla en el navegador).
Capturas de referencia para comparar visualmente lo que se construye:
- `tablero.png`: escritorio, 1440 px de ancho.
- `tablero-celular.png`: celular, 390 px de ancho (las grillas se apilan).

Al terminar cada bloque del frontend, sacar una captura y compararla contra `tablero.png`.

La maqueta tiene **datos de ejemplo**:
octubre y noviembre 2026 se basan en los resultados reales; enero–septiembre y las alertas son inventados.
Original editable en Claude Design: https://claude.ai/artifact/Lro7sLfHKZMQTvwgfB9fzR

El frontend debe respetar esta estructura y estilo. Los textos de la maqueta son la referencia de tono (español rioplatense, voseo: "Arrastrá", "Cargá").

## Bloques (de arriba hacia abajo)

| # | Bloque | Contenido | Datos (endpoint / tabla) |
|---|---|---|---|
| 1 | Encabezado | Etiqueta "SPORT CLUB · COBRANZA", título, mes seleccionado, selector de mes, botón "Descargar excepciones (.xlsx)" | `conciliaciones.periodo` |
| 2 | Cargar un mes nuevo | Dos zonas de arrastre (PROCESADOR MP y REPORTE BC) + botón "Conciliar <mes>" | `POST /conciliaciones` |
| 3 | Indicadores (4 tarjetas) | % cobros conciliados (OK / cobros MP), monto conciliado, faltan en BC (cantidad · $), exceso de comisión ($ y cantidad) | `conciliaciones` |
| 4 | Monto con problemas por mes | Barras apiladas por mes del año: exceso de comisión (azul) + cobros faltantes (naranja). Mes futuro: barra punteada vacía. Etiqueta de valor solo en los picos | `conciliaciones` (12 meses) |
| 5 | Exceso de comisión por negocio | Barras horizontales del mes seleccionado, ordenadas de mayor a menor, con cantidad de cobros | `resumen_negocio` |
| 6 | Alertas automáticas | Panel naranja claro con ícono de advertencia y una frase por alerta | `alertas` |
| 7 | Histórico de conciliaciones | Tabla: Mes, Cobros MP, Conciliados, Faltan en BC, Faltan en MP, Alertas comisión, Estado (chip). Más nuevo arriba | `conciliaciones` |
| 8 | Excepciones del mes (**agregado, no está en la maqueta**) | Entre Alertas e Histórico. Acción "Marcar <mes> como:" con 3 botones (Revisar / Reclamado / Conciliado; el actual con los colores del chip del histórico), filtros (chips de tipo con cantidad, sede/negocio, "Todos los reclamos"), tabla con estado de reclamo y nota editables por fila. Solo tokens de esta guía | `GET /conciliaciones/{id}/excepciones`, `PATCH /excepciones/{id}`, `PATCH /conciliaciones/{id}` |

## Estilo

| Token | Valor |
|---|---|
| Fondo página | `#F4F5F7` |
| Tarjetas | `#FFFFFF`, borde `1px #E3E6EB`, radio 12px, padding 24px |
| Texto | `#12161C`; secundario `#5B6472` |
| Acento / exceso de comisión | `#2557D6` (azul) |
| Faltantes / advertencias | `#E07A1F` barras, `#B35400` texto, panel `#FFF9F3` con borde `#F2C9A0` |
| Chips de estado | Conciliado `#E6F4EA`/`#1E6B34` · Revisar `#FDEBD8`/`#8A4300` · Reclamado `#E4ECFB`/`#1D3F9E` |
| Tipografía | Títulos y números grandes: Space Grotesk 600. Texto: Inter 400/500/600 |
| Tamaños | H1 36px · H2 18px · KPI 32px · cuerpo 14px · secundario 13px |
| Botones | Alto mínimo 44px, radio 8px. Primario azul, "Conciliar" negro `#12161C`, secundario blanco con borde `#C4C9D1` |
| Ancho máximo | 1280px, centrado; las grillas se apilan en pantallas chicas |

Azul y naranja (no rojo/verde) para que se distingan también con daltonismo.
Formato de números: es-AR (`14.461`, `$765.800`, `$1.028,6 M`, `99,9 %`).
