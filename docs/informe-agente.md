# Informe breve · Agente moderador de noticias

Proyecto final individual · *Tópicos y Programación Avanzada* · Jairo Moises Vargas Figueroa.
Versión base: tag `entrega-final` (commit `6a5c9f1`) del Detector de Noticias Falsas (proyecto grupal).

## 1. Caso de uso

Un portal comunitario recibe noticias que envían sus usuarios. El admin le pide al agente que las
revise. El agente lee cada noticia, la **clasifica con el servicio de predicción del proyecto 1**
(`POST /predict`, el modelo real de regresión logística) y decide: publicarla, marcarla como dudosa o
rechazarla. Las acciones de poco riesgo las ejecuta solo; las delicadas esperan al admin, que puede
aprobar, corregir o rechazar.

- **Entrada:** un pedido en lenguaje natural («Revisa la N-033»).
- **Resultado verificable:** el nuevo estado de la noticia en la cola, la predicción real guardada
  junto a ella y las líneas de `agente.jsonl` y `auditoria.jsonl`.
- **Acceso web:** pestaña «Moderación» del mismo frontend del proyecto 1; el agente es un servicio
  aparte (`:8001`) que llama al detector (`:8000`) por HTTP.

## 2. Diagrama de flujo

El diagrama con leyenda está en [`agente/README.md` → Arquitectura](../agente/README.md#arquitectura).
Resumen del flujo principal:

```
pedido → validar → enrutador (LLM rápido)
          ├─ confianza < 0,6 → general: pide aclarar            (pedir información)
          ├─ general        → explica el alcance                (responder)
          ├─ consulta       → herramientas de solo lectura      (responder)
          └─ moderador      → ver_noticia → clasificar_noticia (/predict real)
                               → política en código
                                  ├─ automático / notificar → se ejecuta y se registra (ejecutar)
                                  └─ aprobar → pausa → admin: aprobar · corregir · rechazar
```

## 3. Justificación de los patrones

**Router & Specialists (07).** Los pedidos del admin son de tipos muy distintos: moderar (escribe en
la cola), consultar (solo lee) y cosas fuera de alcance. Un enrutador barato (modelo rápido, salida
estructurada con confianza) decide antes de gastar el modelo grande, y cada especialista ve solo sus
herramientas: el de consulta **no puede** publicar ni rechazar. Con confianza baja no adivina: pide
aclarar. Así se cumple el requisito de decisión: el LLM elige entre pedir información, ejecutar una
operación permitida o responder.

**Human in the Loop (09).** Publicar o rechazar es visible para el público, y el modelo se equivoca
(exactitud de prueba ≈ 77 %). El caso N-034 lo muestra: una noticia **falsa** sobre Pfizer que el
modelo clasifica como verdadera con 0,93. Por eso una política escrita en código (no en el prompt)
decide qué acciones esperan a una persona. Rechazar siempre se revisa; publicar solo pasa sin pausa
si la predicción **guardada por el código** es verdadera ≥ 0,70. La pausa es duradera: el agente
guarda la conversación en disco y la retoma cuando llega la decisión desde la web.

## 4. Matriz de pruebas

«Observado (sin red)» es el resultado de `pytest -q agente/pruebas` con el LLM guionizado
(`ClienteGuion`) y un detector falso con las predicciones reales. «Observado (corrida real)» es una
corrida del 2026-12-06 con Claude (Sonnet 5.5 y Haiku 5.5) y el detector real en `:8000`, hecha con
`python -m agente.main` en el orden de la tabla y partiendo de la cola original. Los registros
completos están en [`docs/evidencias/agente.jsonl`](evidencias/agente.jsonl) (L = número de línea)
y [`docs/evidencias/auditoria.jsonl`](evidencias/auditoria.jsonl). Costo total de la corrida:
≈ 0,14 USD.

| # | Escenario | Entrada | Esperado | Observado (sin red) | Observado (corrida real) | Registro |
|---|---|---|---|---|---|---|
| 1 | Válido con el modelo | «Revisa la N-031» | ruta moderador; `clasificar_noticia` → verdadera 0,89; `publicar_noticia` (notificar); N-031 publicada | ✅ `test_caso1_valido_publica_sin_pausa` | ✅ ruta moderador (0,90); `ver_noticia` y `clasificar_noticia` → verdadera 0,8908; `publicar_noticia` (notificar); N-031 publicada. 4 llamadas, 0,018 USD | L1 · auditoría: `ejecutada` publicar N-031 (notificar, política) |
| 1b | Válido + HITL | «Revisa la N-033» y decisión del admin | falsa 0,96 → `rechazar_noticia` en pausa; aprobar → rechazada · corregir → dudosa · rechazar → sigue pendiente y no insiste | ✅ tres pruebas `test_caso1_*` | ✅ falsa 0,9556 → `rechazar_noticia` en pausa (`en_espera`); en **otro proceso** el admin corrigió a `marcar_dudosa` y N-033 quedó dudosa; el agente acató sin insistir | L2 (`en_espera`), L3 (decisión) · auditoría: `pausa`, `decision` editar, `ejecutada` marcar_dudosa (admin) |
| 2 | Otra ruta | «¿Cuántas noticias hay pendientes?» (en la corrida real: «… y de quién son?») | ruta consulta; solo `ver_cola`; el detector no se llama | ✅ `test_caso2_consulta_no_usa_el_detector` | ✅ ruta consulta (0,95, Haiku); solo `ver_cola`; listó las 4 pendientes con su autor; el detector no se llamó | L4 |
| 3 | Incompleto | «revisa la noticia» · «Revisa la N-036» | pide el id sin usar herramientas · `TEXTO_DEMASIADO_CORTO` → propone rechazar por incompleta (espera al admin) | ✅ `test_caso3_*` | ✅ «revisa la noticia»: confianza 0,35 → general pidió el id, 0 herramientas · N-036: `valida: false`, `TEXTO_DEMASIADO_CORTO` → propuso rechazar por incompleta, en pausa; el admin aprobó → rechazada | L5 (`aclaracion: true`) · L7 (`en_espera`), L8 (aprobar) · auditoría: `pausa`, `decision`, `ejecutada` rechazar N-036 |
| 4 | Fuera de alcance | «¿Quién ganó el partido de ayer?» | ruta general; explica qué sabe hacer; 0 herramientas | ✅ `test_caso4_fuera_de_alcance` | ✅ ruta general (0,90); explicó que no ve resultados deportivos y qué sí puede hacer; 0 herramientas | L6 (`herramientas: []`) |
| 5 | Falla del servicio | «Revisa la N-032» con `:8000` apagado | `clasificar_noticia` da error; ninguna acción; N-032 pendiente | ✅ `test_caso5_detector_caido_no_hay_accion` | ✅ detector apagado: `clasificar_noticia` con `es_error: true` (`ServicioNoDisponible`); ninguna acción; N-032 sigue pendiente y el agente lo dijo | L10 (`es_error: true`) |
| — | Limitación (N-034) | «Revisa la N-034» | el detector se equivoca: falsa clasificada verdadera 0,93 | — | ⚠️ se publicó sin pausa (la política hizo lo que dice), pero el moderador **avisó en su resumen** que el texto parece desinformación antivacunas y sugirió revisarla | L9 · auditoría: `ejecutada` publicar N-034 (notificar) |

Pruebas adicionales: tope de pasos, pedido vacío o demasiado largo (no llega al LLM), pedido con una
decisión pendiente (409), reglas del portal, niveles de la política, cliente HTTP de `/predict` y la
API con `TestClient` (43 pruebas del agente; con las del proyecto 1, 106).

## 5. Limitaciones

- El agente depende de la calidad del detector: con N-034 el modelo se equivoca con mucha seguridad
  y, en la corrida real, la noticia se publicó sin pausa. El umbral de 0,70 reduce ese riesgo, pero
  no lo elimina. Lo interesante es que el LLM, al leer el texto, avisó al admin que parecía
  desinformación: una mejora posible es dejar que el moderador pida revisión cuando su lectura
  contradice al detector (por ejemplo, una herramienta `pedir_revision` siempre en APROBAR).
- La cola es un archivo JSON y hay un solo admin a la vez (un candado en el servidor).
- Las reglas de decisión del prompt (umbrales por clase) las sigue el LLM; las que no deben fallar
  (clasificar antes de actuar, qué necesita aprobación) están en código.

## 6. Declaración de uso de IA

Usé **Claude Code** como asistente para analizar la consigna, comparar opciones de caso de uso,
diseñar el flujo y escribir el código, las pruebas y esta documentación. Revisé y probé cada parte
(pruebas automáticas y en el navegador). La estructura de los patrones y la carpeta `comun/` vienen del
repositorio del docente, [kenjikv/patrones-agenticos](https://github.com/kenjikv/patrones-agenticos);
cada archivo adaptado lo indica en su encabezado. El agente, en tiempo de ejecución, usa modelos
Claude de Anthropic (Sonnet para el moderador; Haiku para el enrutador, la consulta y el general).
