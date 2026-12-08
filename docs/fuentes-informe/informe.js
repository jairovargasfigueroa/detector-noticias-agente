// Informe técnico breve del agente moderador (Word). Uso: node informe.js <diagrama.png> <salida.docx>
const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, AlignmentType,
  HeadingLevel, LevelFormat, WidthType, ShadingType, BorderStyle, ExternalHyperlink, Footer, PageNumber,
} = require("docx");

const [, , rutaDiagrama, salida] = process.argv;
const FUENTE = "Arial";
const ANCHO = 9360; // carta con márgenes de 1": 12240 - 2 * 1440

// Texto con **negritas** y `código`
function runs(texto, base = {}) {
  return texto.split(/(\*\*[^*]+\*\*|`[^`]+`)/).filter(Boolean).map((t) => {
    if (t.startsWith("**")) return new TextRun({ ...base, text: t.slice(2, -2), bold: true });
    if (t.startsWith("`")) return new TextRun({ ...base, text: t.slice(1, -1), font: "Consolas" });
    return new TextRun({ ...base, text: t });
  });
}
const p = (texto, opc = {}) => new Paragraph({ children: runs(texto), spacing: { after: 120 }, ...opc });
const vineta = (texto) => new Paragraph({ children: runs(texto), numbering: { reference: "vinetas", level: 0 }, spacing: { after: 60 } });
const h1 = (texto) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(texto)] });

const borde = { style: BorderStyle.SINGLE, size: 4, color: "B7BEC8" };
const bordes = { top: borde, bottom: borde, left: borde, right: borde };

function tabla(anchos, filas, tam = 18, encabezado = true) {
  return new Table({
    width: { size: ANCHO, type: WidthType.DXA },
    columnWidths: anchos,
    rows: filas.map((fila, i) => new TableRow({
      tableHeader: encabezado && i === 0,
      children: fila.map((celda, j) => new TableCell({
        borders: bordes,
        width: { size: anchos[j], type: WidthType.DXA },
        shading: encabezado && i === 0 ? { fill: "DCE4F2", type: ShadingType.CLEAR, color: "auto" } : undefined,
        margins: { top: 60, bottom: 60, left: 100, right: 100 },
        children: [new Paragraph({ children: runs(celda, { size: tam, bold: (encabezado && i === 0) || (!encabezado && j === 0) || undefined }) })],
      })),
    })),
  });
}

const contenido = [
  new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun("Informe técnico · Agente moderador de noticias")] }),
  p("**Proyecto final individual** · Tópicos y Programación Avanzada"),
  p("**Estudiante:** Jairo Moises Vargas Figueroa"),
  new Paragraph({
    spacing: { after: 120 },
    children: [
      new TextRun({ text: "Repositorio: ", bold: true }),
      new ExternalHyperlink({
        link: "https://github.com/jairovargasfigueroa/detector-noticias-agente",
        children: [new TextRun({ text: "github.com/jairovargasfigueroa/detector-noticias-agente", style: "Hyperlink" })],
      }),
    ],
  }),
  p("**Versión base:** tag `entrega-final` (commit `6a5c9f1`) del Detector de Noticias Falsas del primer parcial."),

  h1("1. Objetivo y problema"),
  p("**Problema.** Un portal comunitario recibe noticias escritas por sus usuarios y alguien tiene que decidir cuáles se muestran. El detector del primer parcial dice si un texto parece falso, pero no decide ni actúa: el administrador (admin) tendría que revisar cada noticia a mano."),
  p("**Objetivo.** Un agente que modera la cola junto con el admin. El admin le escribe un pedido en lenguaje natural («Revisa la N-033»); el agente lee la noticia, la clasifica con el servicio real `POST /predict` y decide publicarla, marcarla como dudosa o rechazarla. Lo de poco riesgo lo ejecuta solo; lo delicado se detiene y espera que el admin apruebe, corrija o rechace."),
  tabla([2200, 7160], [
    ["Tarea", "Moderar la cola de noticias del portal."],
    ["Entrada", "Un pedido del admin: revisar una noticia por su id, consultar la cola u otra cosa."],
    ["Resultado verificable", "El estado de la noticia (`publicada`, `dudosa`, `rechazada` o sigue `pendiente`), la predicción real guardada con ella y los registros `agente.jsonl` (una línea por pedido) y `auditoria.jsonl` (una por acción)."],
    ["Acceso web", "Pestaña **Moderación** del frontend del proyecto 1; el agente es un servicio aparte (`:8001`) que llama al detector (`:8000`) por HTTP."],
  ], 19, false),
  p(""),
  p("**Qué decide el LLM.** Según el pedido o el resultado de una herramienta, el agente **pide información** (pedido ambiguo, «revisa la noticia»), **ejecuta una operación permitida** (clasificar y proponer una acción, que pasa por la política) o **responde** (consulta, fuera de alcance o detector caído)."),

  h1("2. Patrones y justificación"),
  p("Se usan tres de los nueve patrones vistos en clase, numerados como en el material del docente:"),
  tabla([1900, 3230, 4230], [
    ["Patrón", "Dónde interviene", "Por qué"],
    ["**Tool use (01)**", "El detector, la cola y las acciones son herramientas: el modelo pide (`clasificar_noticia`, `publicar_noticia`…) y el código ejecuta. `herramientas_moderacion.py`, `detector.py`, `portal.py`.", "El LLM no tiene la cola ni la predicción del modelo propio, y moderar es actuar sobre un sistema. El resultado es exacto, no una opinión. Si `/predict` falla, el error vuelve al modelo como observación y no se toma ninguna acción."],
    ["**Router y especialistas (07)**", "Cada pedido pasa primero por un enrutador (Haiku, salida estructurada) que elige `moderador`, `consulta` o `general`. `enrutador.py`, `mesa_moderacion.py`.", "Los pedidos son de tipos distintos. Cada especialista ve solo sus herramientas: consulta no puede publicar ni rechazar. Con confianza menor a 0,6 no adivina: pide aclarar. El modelo grande (Sonnet) solo se usa para moderar."],
    ["**Human in the Loop (09)**", "Antes de cada acción, una política escrita en código decide el nivel: automático, notificar o aprobar. Si es aprobar, la conversación se guarda en disco y espera al admin. `politica_aprobacion.py`, `puerta_humana.py`, `punto_de_control.py`.", "Publicar o rechazar es visible para el público y el detector se equivoca (≈ 77 % de exactitud). Rechazar siempre pide aprobación; publicar va solo si la predicción guardada por el código es verdadera ≥ 0,70. El modelo no puede saltarse la política."],
  ]),

  h1("3. Diagrama de flujo"),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new ImageRun({
      type: "png",
      data: fs.readFileSync(rutaDiagrama),
      transformation: { width: 600, height: 573 },
      altText: { title: "Diagrama de flujo", description: "Flujo del agente moderador: validación, enrutador, especialistas, herramientas, política de aprobación y decisión del admin", name: "diagrama" },
    })],
  }),
  p("Todo camino termina en un FIN. Un pedido inválido se responde con 422 / 409 sin llegar al LLM. Si es válido, el enrutador elige el especialista: consulta y general responden y terminan. El moderador pide herramientas y cada acción que propone pasa por la política; el resultado (lo ejecutado, el error del detector o la decisión del admin) vuelve al moderador como observación. Cuando ya no pide herramientas, escribe el resumen y el pedido termina."),

  h1("4. Matriz de pruebas"),
  p("Corrida real del 2026-12-07 con el detector en `:8000` (Sonnet para el moderador, Haiku para el resto; ≈ 0,07 USD). **L** es la línea de `docs/evidencias/agente.jsonl`. La cola usa cuatro noticias reales del corpus: N-031, N-032, N-033 y N-036."),
  tabla([420, 1180, 1520, 2240, 2700, 1300], [
    ["#", "Escenario", "Entrada", "Resultado esperado", "Resultado observado", "Registro"],
    ["1", "Válido, usa el modelo", "«Revisa la N-031»", "Clasifica con el detector y, si es verdadera ≥ 0,70, publica sin pausa.", "✅ Verdadera 0,89; `publicar_noticia` en nivel notificar; publicada.", "L1 · `ejecutada`"],
    ["1b", "Válido, con aprobación", "«Revisa la N-033»", "Falsa ≥ 0,60: propone rechazar y espera la decisión del admin.", "✅ Falsa 0,96; queda en espera. El admin, en otro proceso, la corrige a dudosa y el agente acata.", "L2, L3 · `pausa`, `decision`"],
    ["2", "Otra ruta", "«¿Cuántas noticias hay pendientes y de quién son?»", "Ruta consulta: solo lectura, no usa el detector.", "✅ Ruta consulta (0,95); solo `ver_cola`; lista las pendientes.", "L4"],
    ["3", "Incompleto", "«revisa la noticia»", "Pide el id de la noticia sin usar herramientas.", "✅ Confianza 0,35: el especialista general pide el id; 0 herramientas.", "L5 · `aclaracion`"],
    ["3b", "Incompleto (texto corto)", "«Revisa la N-036»", "El detector rechaza el texto; propone rechazar por incompleta y espera.", "✅ `TEXTO_DEMASIADO_CORTO`; propone rechazar; el admin aprueba.", "L7, L8"],
    ["4", "Fuera de alcance", "«¿Quién ganó el partido de ayer?»", "Ruta general: explica qué sabe hacer, sin herramientas.", "✅ Ruta general (0,90); lo explica; 0 herramientas.", "L6"],
    ["5", "Falla del servicio", "«Revisa la N-032» con `:8000` apagado", "Error claro, ninguna acción, la noticia sigue pendiente.", "✅ `clasificar_noticia` devuelve error; ninguna acción; N-032 sigue pendiente.", "L9 · `es_error`"],
  ], 16),
  p(""),
  p("Cada caso tiene además su prueba automática sin red (`agente/pruebas/test_casos.py`); en total pasan **106 pruebas** en la CI. El enrutador se evaluó aparte como clasificador: **16/16** pedidos bien enrutados con el umbral 0,6 (`docs/evidencias/evaluacion_enrutador.txt`)."),

  h1("5. Declaración de uso de asistentes de IA"),
  p("Usé **Claude Code** (Anthropic) como asistente para analizar la consigna, comparar casos de uso, diseñar el flujo y escribir el código, las pruebas y la documentación. Revisé y probé cada parte con pruebas automáticas, una corrida real y pruebas en el navegador. La estructura de los patrones y la carpeta `comun/` vienen del repositorio del docente (kenjikv/patrones-agenticos), y cada archivo adaptado lo indica en su encabezado. En ejecución, el agente usa Claude Sonnet (moderador) y Claude Haiku (enrutador, consulta y general)."),
];

const doc = new Document({
  creator: "Jairo Moises Vargas Figueroa",
  title: "Informe técnico · Agente moderador de noticias",
  styles: {
    default: { document: { run: { font: FUENTE, size: 22 } } },
    paragraphStyles: [
      { id: "Title", name: "Title", basedOn: "Normal", next: "Normal", run: { font: FUENTE, size: 34, bold: true, color: "1F3A6B" }, paragraph: { spacing: { before: 0, after: 200 }, keepNext: true } },
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true, run: { font: FUENTE, size: 28, bold: true, color: "1F3A6B" }, paragraph: { spacing: { before: 280, after: 120 }, keepNext: true, outlineLevel: 0 } },
    ],
  },
  numbering: { config: [{ reference: "vinetas", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], size: 18, color: "666666" })] })] }) },
    children: contenido,
  }],
});

Packer.toBuffer(doc).then((buf) => fs.writeFileSync(salida, buf));
