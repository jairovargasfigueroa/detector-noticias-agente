# Informe técnico · Agente moderador de noticias

**Proyecto final individual** · *Tópicos y Programación Avanzada*
**Estudiante:** Jairo Moises Vargas Figueroa
**Repositorio:** [jairovargasfigueroa/detector-noticias-agente](https://github.com/jairovargasfigueroa/detector-noticias-agente)
**Versión base:** tag `entrega-final` (commit `6a5c9f1`) del Detector de Noticias Falsas, proyecto grupal del primer parcial.
**Patrones:** Tool use (01) + Router y especialistas (07) + Human in the Loop (09), numerados como en el material del docente.

---

## 1. Caso de uso

Un portal comunitario de noticias recibe textos que envían sus usuarios. Antes de mostrarlos al
público, alguien tiene que decidir qué se publica. El agente hace ese trabajo de moderación junto con
el administrador (admin) del portal:

1. El admin le escribe un pedido en lenguaje natural, por ejemplo «Revisa la N-033».
2. El agente lee la noticia y la **clasifica con el servicio de predicción del primer parcial**
   (`POST /predict`, el modelo real de regresión logística con TF-IDF).
3. Con ese resultado decide: **publicarla**, **marcarla como dudosa** (se publica con advertencia) o
   **rechazarla**.
4. Lo de poco riesgo lo ejecuta solo. Lo delicado **se detiene y espera al admin**, que puede aprobar,
   corregir (elegir otra acción) o rechazar la propuesta.

| | |
|---|---|
| **Tarea** | Moderar la cola de noticias del portal. |
| **Entrada** | Un pedido del admin: revisar una noticia por su id, consultar la cola u otra cosa. |
| **Resultado verificable** | El estado de la noticia en la cola (`publicada`, `dudosa`, `rechazada` o sigue `pendiente`), la predicción real guardada junto a ella y una línea por pedido en `agente.jsonl` y por acción en `auditoria.jsonl`. |
| **Acceso web** | Pestaña **Moderación** del mismo frontend del proyecto 1. |

La cola tiene cuatro noticias **reales del corpus** del primer parcial, elegidas con el modelo de
producción para cubrir los casos reproducibles que pide la consigna:

| Id | Noticia | Detector (real) | Qué se espera |
|---|---|---|---|
| N-031 | Moderna inicia ensayo de vacuna contra COVID-19 en menores de 12 años | verdadera 0,89 | se publica sin pausa |
| N-032 | Llegan a México 170 mil 625 vacunas contra Covid de Pfizer-BioNTech | verdadera 0,62 | dudosa (no llega a 0,70); con el detector apagado, error claro y sigue pendiente |
| N-033 | Alejandra Ávalos explota "AMLO hundirá a México en la pobreza" | falsa 0,96 | rechazar → espera al admin |
| N-036 | Mascarillas para carnaval (texto de 11 palabras) | `TEXTO_DEMASIADO_CORTO` | rechazar por incompleta → espera al admin |

## 2. Diagrama del flujo

```mermaid
flowchart TD
    A[Admin en la pestaña Moderación] -->|POST /agente/mensaje| V{Validar pedido<br/>vacío · largo · decisión pendiente}
    V -->|inválido| X([FIN: respuesta 422 / 409, se registra y no llega al LLM])
    V --> R[Enrutador<br/>modelo rápido · salida estructurada<br/>especialista + confianza + motivo]
    R -->|confianza menor a 0,6| G1[general: pide aclarar]
    R -->|general| G2[general: explica qué sabe hacer]
    R -->|consulta| C[consulta: ver_cola · ver_noticia · buscar_noticias]
    R -->|moderador| M[Moderador<br/>bucle de herramientas · máx. 10 pasos]
    M --> P[clasificar_noticia]
    P -->|HTTP, espera máx. 10 s| D[(Detector /predict :8000)]
    D -->|no responde| E[error: no hay acción, la noticia queda pendiente]
    D -->|predicción| M
    E -->|el error vuelve como observación| M
    M -->|propone publicar / dudosa / rechazar| Q{Política de aprobación<br/>en código}
    Q -->|automático / notificar| H[se ejecuta y se registra en auditoría]
    H -->|el resultado vuelve como observación| M
    Q -->|aprobar| S[Pausa: la conversación se guarda en disco]
    S --> T[Tarjeta: Aprobar · Corregir · Rechazar]
    T -->|POST /agente/decision| M
    M -->|ya no pide herramientas| F([FIN: resumen al admin · terminado · línea en agente.jsonl])
    C -->|responde| F
    G1 -->|responde| F
    G2 -->|responde| F

    classDef llm fill:#e8eefc,stroke:#2f5bd3
    classDef codigo fill:#e3f3ea,stroke:#1f7a4d
    classDef humano fill:#fbe9e7,stroke:#c2362f
    classDef fin fill:#eeeeee,stroke:#333333,stroke-width:2px
    class R,M,C,G1,G2 llm
    class V,Q,P,H,E codigo
    class A,S,T humano
    class F,X fin
```

**Leyenda:** azul = decide un LLM · verde = código determinista · rojo = interviene la persona · gris = fin del pedido. Todo camino termina en un FIN.

**Cómo se cumple el requisito de decisión.** El LLM elige el siguiente paso según el pedido o el
resultado de una herramienta:

- **Pide información** cuando el pedido es ambiguo («revisa la noticia») o la confianza del enrutador
  es baja.
- **Ejecuta una operación permitida** cuando el pedido es moderar: clasifica y propone publicar,
  marcar como dudosa o rechazar. Lo que propone pasa por la política.
- **Responde** cuando es una consulta o algo fuera de alcance, o cuando el detector falla.

## 3. Patrones elegidos y justificación

| Patrón | Dónde interviene | Archivos |
|---|---|---|
| **Tool use (01)** | En todo el flujo: el detector, la cola y las acciones son herramientas que el modelo pide y el código ejecuta. | `herramientas_moderacion.py`, `detector.py`, `portal.py`, `moderador.py` |
| **Router y especialistas (07)** | Al **entrar** cada pedido: una llamada barata decide qué especialista lo atiende. | `enrutador.py`, `especialista.py`, `mesa_moderacion.py` |
| **Human in the Loop (09)** | **Antes de cada acción** del moderador: la política decide si se ejecuta sola o espera al admin. | `politica_aprobacion.py`, `puerta_humana.py`, `punto_de_control.py`, `moderador.py` |

**¿Por qué Tool use?** El docente lo recomienda para datos actuales o privados, cálculos exactos y
actuar sobre sistemas, y este caso tiene las tres cosas:

- **Datos que el LLM no tiene:** la cola del portal y, sobre todo, la predicción del modelo propio del
  primer parcial. El LLM no puede saber qué dice el detector sin llamar a `/predict`.
- **Un resultado exacto, no una opinión:** la clase y la probabilidad salen del modelo real; el LLM no
  las adivina (regla 2 del prompt).
- **Actuar sobre un sistema:** publicar, marcar como dudosa y rechazar cambian el estado de la cola.

El modelo nunca ejecuta nada: solo pide, por ejemplo, `clasificar_noticia(N-031)`, y el código hace la
llamada HTTP, valida el id y devuelve el resultado o el error. Así se maneja el caso 5: si el detector
no responde, el error vuelve al modelo como observación y no se toma ninguna acción. El riesgo que el
docente marca para este patrón, «acciones irreversibles sin control», es el que cubre Human in the Loop.

**¿Por qué Router y especialistas?** Al admin le llegan pedidos de tres tipos muy distintos:

- **moderar**, que escribe en la cola;
- **consultar**, que solo lee;
- **algo fuera de alcance**.

Si un solo agente tuviera todas las herramientas, una pregunta como «¿cuántas hay pendientes?» podría
terminar publicando algo. Con el router, cada especialista ve **solo** sus herramientas: el de consulta
no tiene forma de publicar ni rechazar, y el general no tiene herramientas. Además, el enrutador usa el
modelo rápido (Haiku), así que el modelo grande (Sonnet) solo se usa cuando hay que moderar. Si la
confianza es menor a 0,6, no adivina: deriva al general con la orden de pedir aclaración.

**¿Por qué Human in the Loop?** Publicar o rechazar una noticia es **visible para el público**, y el
detector se equivoca: su exactitud en el conjunto de prueba es de alrededor del 77 %, o sea, falla en
una de cada cuatro noticias aproximadamente. Por eso las acciones
pasan por una **política escrita en código, no en el prompt**: el modelo no puede saltársela ni
"convencerla".

| Acción | Nivel | Motivo |
|---|---|---|
| leer y clasificar | automático | no cambian nada |
| marcar como dudosa | notificar | la noticia queda visible, pero con advertencia |
| publicar | notificar solo si la predicción **guardada por el código** es verdadera ≥ 0,70; si no, **aprobar** | el modelo no puede inventar la probabilidad |
| rechazar | **aprobar** siempre | quitarle visibilidad a un usuario es lo más delicado |

Cuando el nivel es *aprobar*, el agente **guarda la conversación en disco y termina**, igual que la
pausa duradera del ejemplo del docente. La página muestra la tarjeta y la decisión del admin retoma la
conversación donde quedó, incluso desde otro proceso. Si el admin rechaza una acción, cualquier otra
acción que el agente intente después sobre esa noticia vuelve a revisión, para que no insista por otra
vía.

## 4. Integración con el proyecto base

```
Navegador (React, :5173)
   ├── pestañas Analizar · Lote · Métricas ──► API del detector (FastAPI, :8000)  ← proyecto 1, sin cambios
   └── pestaña Moderación ──► API del agente (FastAPI, :8001) ──HTTP──► POST /predict (:8000)
```

- El agente es un **servicio aparte**, pero vive en el mismo repositorio. Usa el detector igual que la
  página, por HTTP: no importa su código. Así, el resultado real del modelo entra al flujo principal y
  se puede probar la caída del servicio apagándolo de verdad.
- El código del proyecto 1 (`api/`, `src/`, `models/`) no se modificó. Lo agregado:
  - `agente/`;
  - `comun/` (del docente);
  - la pestaña Moderación;
  - la sección `agente` de `params.yaml`.

## 5. Límites y registro

| Límite | Valor |
|---|---|
| Largo del pedido | 1.000 caracteres; si se pasa, se rechaza sin llamar al LLM. |
| Confianza mínima del enrutador | 0,6 |
| Pasos del moderador / de la consulta | 10 / 6. Al llegar al tope, el estado es `tope` y se responde con un mensaje honesto. |
| Espera máxima por `/predict` | 10 s |
| Formato de id | `N-000`; cualquier otro formato es un error que el modelo puede leer. |
| Reglas fijas en código | No se actúa sin clasificar antes; solo se actúa sobre noticias pendientes. |

Todos los valores ajustables están en `params.yaml`, en la sección `agente`.

**Registros** (archivos JSON Lines de solo agregar):

- **`agente.jsonl`**, una línea por pedido. Registra:
  - la ruta elegida (especialista, confianza, motivo);
  - cada herramienta, con su entrada, nivel, resultado y si fue error;
  - el estado final (`terminado`, `en_espera`, `tope`, `error`);
  - la respuesta, las llamadas al LLM y el costo.

  Los pedidos inválidos también quedan registrados.
- **`auditoria.jsonl`**, una línea por acción: `ejecutada` (con nivel y quién la autorizó), `pausa` y
  `decision` (aprobar, rechazar o editar, con el motivo).

## 6. Matriz de pruebas

La corrida real se hizo el 2026-12-07 con Claude (Sonnet 5.5 para el moderador y Haiku 5.5 para el
resto) y el detector real en `:8000`. Se usó `python -m agente.main`, partiendo de la cola original y
en el orden de la tabla. Los registros completos están en
[`evidencias/agente.jsonl`](evidencias/agente.jsonl) y
[`evidencias/auditoria.jsonl`](evidencias/auditoria.jsonl); en la tabla, **L** es el número de línea
de `agente.jsonl`. La corrida completa costó alrededor de 0,07 USD.

| # | Escenario | Entrada | Resultado esperado | Resultado observado | Registro |
|---|---|---|---|---|---|
| 1 | Válido, usa el modelo | «Revisa la N-031» | Clasifica, verdadera 0,89; publica sin pausa | ✅ Ruta moderador (0,95). `clasificar_noticia` devolvió verdadera 0,8908; `publicar_noticia` en nivel notificar; N-031 publicada | L1 · auditoría: `ejecutada` (política) |
| 1b | Válido, con aprobación humana | «Revisa la N-033» y luego la decisión del admin | Falsa 0,96; propone rechazar y espera | ✅ Propuso `rechazar_noticia` y quedó `en_espera`. En **otro proceso** el admin corrigió a «marcar como dudosa»; N-033 quedó dudosa y el agente acató sin insistir | L2, L3 · auditoría: `pausa`, `decision` (editar), `ejecutada` (admin) |
| 2 | Otra ruta | «¿Cuántas noticias hay pendientes y de quién son?» | Ruta consulta; solo lectura; no usa el detector | ✅ Ruta consulta (0,95). Solo `ver_cola`; listó las 2 que quedaban pendientes (N-032 y N-036) con su autor | L4 |
| 3 | Incompleto | «revisa la noticia» | Pide el id sin usar herramientas | ✅ Confianza 0,35; el especialista general pidió el id; 0 herramientas | L5 (`aclaracion: true`) |
| 3b | Incompleto (texto corto) | «Revisa la N-036» | El detector rechaza el texto; propone rechazar por incompleta y espera | ✅ `TEXTO_DEMASIADO_CORTO`; propuso rechazar, quedó en espera; el admin aprobó y N-036 quedó rechazada | L7, L8 · auditoría: `pausa`, `decision`, `ejecutada` |
| 4 | Fuera de alcance | «¿Quién ganó el partido de ayer?» | Ruta general; explica qué sabe hacer | ✅ Ruta general (0,90). Explicó que no ve resultados deportivos y qué sí puede hacer; 0 herramientas | L6 |
| 5 | Falla del servicio de predicción | «Revisa la N-032» con `:8000` apagado | Error claro, ninguna acción, la noticia sigue pendiente | ✅ `clasificar_noticia` devolvió error (`ServicioNoDisponible`); no hubo acción; el agente avisó que N-032 queda pendiente | L9 (`es_error: true`) |

Cada caso también tiene su **prueba automática sin red** en `agente/pruebas/test_casos.py`, que usa el
doble de prueba `ClienteGuion` del docente y un detector falso con las mismas predicciones. Hay además
pruebas de:

- el tope de pasos;
- los pedidos inválidos;
- la decisión pendiente;
- las reglas del portal;
- los niveles de la política;
- el cliente HTTP de `/predict`;
- la API completa.

En total son **43 pruebas del agente** y **106 con las del proyecto 1**, y todas pasan en la CI de GitHub.

### Evaluación del enrutador

Como en el ejemplo 07 del docente, el enrutador se mide **como un clasificador**:
`python -m agente.evaluar_enrutador` pasa 16 pedidos etiquetados (`agente/datos/casos_enrutador.json`:
6 de moderar, 5 de consulta, 3 fuera de alcance y 2 ambiguos que deben ir a pedir aclaración) y
compara el destino efectivo con el esperado. Incluye casos difíciles, como «¿En qué estado quedó la
N-033?» (nombra una noticia, pero solo pregunta) o «Escríbeme un poema sobre las vacunas».

| Umbral | Exactitud | Qué pasa |
|---|---|---|
| 0,6 (el elegido) | **16/16** | los dos ambiguos tienen confianza 0,30–0,35 y van a pedir aclaración |
| 0,9 | 16/16 | igual: los pedidos claros tienen confianza 0,90–0,95 |
| 0,95 | 11/16 | cinco pedidos claros (confianza 0,90) se van a «general»: un umbral muy alto pide aclarar de más |

Por eso se eligió 0,6: separa bien los pedidos ambiguos (≈ 0,3) de los claros (≥ 0,9) con margen
a los dos lados. Salida completa en [`evidencias/evaluacion_enrutador.txt`](evidencias/evaluacion_enrutador.txt).

## 7. Limitaciones

- **El agente depende de la exactitud del detector** (≈ 77 %). Si el detector da una noticia falsa como
  verdadera con 0,70 o más, se publica sin pausa (nivel *notificar*): el umbral reduce ese riesgo,
  pero no lo elimina.
- **Las reglas de decisión del prompt las sigue el LLM** (los umbrales por clase para elegir la
  acción). Las reglas que no pueden fallar están en código: clasificar antes de actuar y qué acciones
  necesitan aprobación.
- **La cola es un archivo JSON y hay un solo admin a la vez** (un candado en el servidor). En
  producción sería una base de datos con varios moderadores.

## 8. Declaración de uso de asistentes de IA

Durante el desarrollo usé **Claude Code** (Anthropic) como asistente para:

- analizar la consigna;
- comparar opciones de caso de uso;
- diseñar el flujo;
- escribir el código, las pruebas y esta documentación.

Revisé y probé cada parte con pruebas automáticas, una corrida real y pruebas en el navegador.

La estructura de los patrones (enrutador, especialista, mesa, política, puerta humana, punto de
control, auditoría) y la carpeta `comun/` vienen del repositorio del docente,
[kenjikv/patrones-agenticos](https://github.com/kenjikv/patrones-agenticos). Cada archivo adaptado lo
indica en su encabezado.

En ejecución, el agente usa modelos Claude de Anthropic: Sonnet para el moderador y Haiku para el
enrutador, la consulta y el general.
