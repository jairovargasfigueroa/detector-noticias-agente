# Moderador de noticias · Tool use + Router y especialistas + Human in the Loop

Proyecto final (individual) de *Tópicos y Programación Avanzada*: un agente de IA que **modera las
noticias que los usuarios envían a un portal comunitario**, usando como herramienta el detector de
noticias falsas del primer parcial.

> **Versión base:** tag [`entrega-final`](https://github.com/jairovargasfigueroa/detector-noticias-agente/tree/entrega-final)
> (commit `6a5c9f1`), el proyecto grupal del primer parcial (Brayan Garcia y Jairo Vargas).
> Todo lo posterior a ese tag es el agente, trabajo individual de Jairo Vargas.

## La idea

El admin del portal conversa con el agente: «revisa la N-031», «¿cuántas hay pendientes?». El agente
lee la noticia, la **clasifica con el `/predict` real** y decide qué hacer: publicarla, marcarla como
dudosa o rechazarla. Lo de poco riesgo lo hace solo. Lo delicado (rechazar, o publicar algo de lo que
el modelo no está seguro) **se detiene y espera al admin**, que puede aprobar, corregir o rechazar.

Tres patrones de los nueve vistos en clase trabajan juntos en el mismo caso de uso:

| Patrón | Dónde interviene | Por qué |
|---|---|---|
| **Tool use** (01) | `herramientas_moderacion.py`, `detector.py` y `portal.py`: el detector, la cola y las acciones son herramientas; el modelo las pide y el código las ejecuta. | El LLM no tiene la cola ni la predicción del modelo propio, y moderar es actuar sobre un sistema. Si `/predict` falla, el error vuelve como observación y no se actúa. |
| **Router y especialistas** (07) | `enrutador.py` y `mesa_moderacion.py`: cada pedido pasa primero por un enrutador (modelo rápido, salida estructurada) que elige `moderador`, `consulta` o `general`. Con confianza menor a 0,6 no adivina: pide aclarar. | Los pedidos son de tipos distintos (actuar, consultar o algo fuera de alcance). Cada especialista ve solo sus herramientas: `consulta` no puede publicar nada, `general` no tiene herramientas. |
| **Human in the Loop** (09) | `politica_aprobacion.py`, `puerta_humana.py`, `punto_de_control.py` y `moderador.py`: cada acción pasa por una política escrita en código; si el nivel es APROBAR, el agente guarda su estado y espera la decisión del admin. | Publicar o rechazar una noticia es visible para el público y el detector se equivoca (≈ 77 % de exactitud): lo delicado lo decide una persona. |

## El caso de uso

- **Tarea:** moderar la cola de noticias del portal.
- **Entrada:** un pedido en lenguaje natural del admin (por ejemplo «Revisa la N-033»).
- **Resultado verificable:** el estado de la noticia en la cola (`publicada`, `dudosa`, `rechazada` o
  sigue `pendiente`), la predicción real del detector guardada junto a la noticia y las líneas de
  `agente.jsonl` y `auditoria.jsonl`.

La cola (`datos/cola.json`) tiene cuatro noticias **reales del corpus**, elegidas con el modelo de
producción para cubrir los casos reproducibles de la consigna:

| Id | Noticia | Detector | Qué pasa |
|---|---|---|---|
| N-031 | Moderna inicia ensayo de vacuna… | verdadera 0,89 | se publica sola (notifica) |
| N-032 | Llegan a México 170 mil vacunas… | verdadera 0,62 | dudosa: no llega a 0,70 · con el detector apagado: error claro, sigue pendiente |
| N-033 | Alejandra Ávalos explota… | falsa 0,96 | rechazar → **espera al admin** |
| N-036 | Mascarillas para carnaval (texto corto) | `TEXTO_DEMASIADO_CORTO` | rechazar por incompleta → espera al admin |

## Arquitectura

```mermaid
flowchart TD
    A[Admin en la pestaña Moderación] -->|POST /agente/mensaje| V{Validar pedido<br/>vacío · largo · decisión pendiente}
    V -->|inválido| X[422 / 409 y registro]
    V --> R[Enrutador<br/>modelo rápido · salida estructurada]
    R -->|confianza &lt; 0,6| G1[general: pide aclarar]
    R -->|general| G2[general: fuera de alcance]
    R -->|consulta| C[consulta: ver_cola · ver_noticia · buscar_noticias]
    R -->|moderador| M[Moderador<br/>bucle de herramientas · máx. 10 pasos]
    M --> P[clasificar_noticia]
    P -->|HTTP| D[(Detector /predict :8000)]
    D -->|caído| E[error: no hay acción, queda pendiente]
    M --> Q{Política en código}
    Q -->|automático / notificar| H[se ejecuta y se registra]
    Q -->|aprobar| S[Pausa: punto de control en disco]
    S --> T[Tarjeta Aprobar · Corregir · Rechazar]
    T -->|POST /agente/decision| M

    classDef llm fill:#e8eefc,stroke:#2f5bd3
    classDef codigo fill:#e3f3ea,stroke:#1f7a4d
    classDef humano fill:#fbe9e7,stroke:#c2362f
    class R,M,C,G1,G2 llm
    class V,Q,P,H,E,X codigo
    class A,S,T humano
```

Leyenda: azul = decide un LLM · verde = código determinista · rojo = interviene la persona.

| Archivo | Qué hace | Origen |
|---|---|---|
| `enrutador.py` | clasifica el pedido (`Ruta`: especialista, confianza, motivo) | adaptado del 07 del docente |
| `especialista.py` | agente pequeño con sus herramientas y tope de pasos (`consulta`, `general`) | adaptado del 07 |
| `mesa_moderacion.py` | valida → enruta → deriva → registra cada pedido en `agente.jsonl` | adaptado del 07 (`MesaDeAyuda`) |
| `moderador.py` | bucle del moderador con pausa y `reanudar` | adaptado del 09 (`AgenteReembolsos`) |
| `politica_aprobacion.py` | nivel de cada acción, escrito en código | adaptado del 09 |
| `puerta_humana.py` | `PuertaDiferida` (web), `PuertaConsola`, `PuertaFija`; `Decision` | adaptado del 09 |
| `punto_de_control.py`, `auditoria.py` | pausa duradera en disco y bitácora de solo agregar | copiados del 09 |
| `portal.py` | la cola y las reglas fijas (no actuar sin clasificar, solo pendientes) | propio |
| `detector.py` | cliente HTTP de `/predict` con tiempo de espera | propio |
| `herramientas_moderacion.py` | las 7 herramientas y qué especialista ve cada una | propio |
| `equipo.py` | arma todo igual para el servidor, la consola y las pruebas | propio |
| `servidor.py` | API FastAPI en el puerto 8001 | propio |
| `main.py` | demo por consola | propio, mismo esquema que las del docente |
| `../comun/` | cliente de Claude, herramientas, traza y `ClienteGuion` | copiado del docente |

### Herramientas y política

| Herramienta | Nivel | Regla |
|---|---|---|
| `ver_cola`, `ver_noticia`, `buscar_noticias` | automático | solo lectura |
| `clasificar_noticia` | automático | llama al `/predict` real y **guarda** la predicción |
| `marcar_dudosa` | notificar | se ejecuta y queda en la auditoría |
| `publicar_noticia` | notificar si la predicción guardada es verdadera ≥ 0,70; si no, **aprobar** | la probabilidad la lee el código, no el modelo |
| `rechazar_noticia` | **aprobar** siempre | |

Reglas que no dependen del modelo (en `portal.py` y `politica_aprobacion.py`):
- no se publica, rechaza ni marca como dudosa sin clasificar antes (salvo rechazar una noticia que el
  detector declaró inválida);
- solo se actúa sobre noticias pendientes;
- si el admin rechazó una acción sobre una noticia, cualquier otra acción sobre ella vuelve a revisión;
- si `/predict` falla, no se guarda nada y ninguna acción es posible: la noticia queda pendiente.

## Límites y registro

| Límite | Valor (`params.yaml` → `agente`) |
|---|---|
| Largo del pedido | 1.000 caracteres (se rechaza sin llamar al LLM) |
| Confianza mínima del enrutador | 0,6 |
| Pasos del moderador / de consulta | 10 / 6 (al llegar al tope, estado `tope` con un mensaje honesto) |
| Espera por `/predict` | 10 s |
| Noticias por pedido | 5 (indicado en el prompt) |

Registros en `agente/salidas/logs/` (no se suben al repo):
- **`agente.jsonl`**, una línea por pedido: fecha, conversación, mensaje, ruta (especialista,
  confianza, motivo), especialista, herramientas con su entrada, nivel, resultado y si fue error,
  estado (`terminado`, `en_espera`, `tope`, `error`), respuesta, llamadas al LLM y costo. Los
  pedidos inválidos también quedan (`pedido_invalido`).
- **`auditoria.jsonl`**, una línea por acción: `ejecutada` (con nivel y quién la autorizó),
  `pausa` y `decision` (aprobar, rechazar o editar, con el motivo).

## Cómo ejecutarlo

Requisitos: **Python 3.12**, **Node 18 o superior**, Git y una llave de la API de Anthropic.

### Instalación (una sola vez)

```bash
git clone https://github.com/jairovargasfigueroa/detector-noticias-agente.git
cd detector-noticias-agente

# Entorno de Python (Windows; en macOS/Linux: python3.12 -m venv .venv y source .venv/bin/activate)
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m nltk.downloader stopwords

# Frontend
cd frontend
npm install
cd ..
```

El modelo del detector ya viene entrenado en `models/`: no hace falta entrenar.

### Configuración

Copia `.env.example` como `.env` en la raíz del repo y pega tu `ANTHROPIC_API_KEY`
(`copy .env.example .env` en Windows, `cp .env.example .env` en macOS/Linux). El `.env` no se sube
al repositorio. Los límites del agente se ajustan en `params.yaml`, sección `agente`.

### Ejecución (tres terminales, desde la raíz y con el entorno activado)

```bash
# 1. El detector (proyecto 1)
uvicorn api.main:app --port 8000

# 2. El agente
uvicorn agente.servidor:app --port 8001

# 3. La página: abre http://localhost:5173, pestaña «Moderación»
cd frontend && npm run dev
```

Por consola, como las demos del docente:

```bash
python -m agente.main "Revisa la N-031"                    # se publica sola
python -m agente.main "Revisa la N-033"                    # pregunta por consola
python -m agente.main "Revisa la N-033" --decision editar:marcar_dudosa --motivo "mejor advertir"
python -m agente.main "Revisa la N-033" --pausar           # se detiene y guarda el estado
python -m agente.main --reanudar --decision aprobar        # otro proceso lo retoma
python -m agente.main --reiniciar                          # vuelve a la cola original
```

Evaluar el enrutador como un clasificador (16 pedidos etiquetados en `datos/casos_enrutador.json`;
solo llama al enrutador, ≈ 0,002 USD):

```bash
python -m agente.evaluar_enrutador                 # umbral de params.yaml (0,6)
python -m agente.evaluar_enrutador --umbral 0.95   # para ver el efecto de un umbral exigente
```

Pruebas (sin red y sin llave):

```bash
pytest -q agente/pruebas
```

## Pruebas

Los cinco escenarios de la consigna están en `pruebas/test_casos.py`, con el doble de prueba
`ClienteGuion` del docente y un detector falso que devuelve las predicciones reales:

| # | Escenario | Entrada | Esperado |
|---|---|---|---|
| 1 | Válido con el modelo | «Revisa la N-031» | moderador → clasificar → publicar (notificar) → publicada |
| 1b | Válido + HITL | «Revisa la N-033» | rechazar → en espera → aprobar / corregir / rechazar |
| 2 | Otra ruta | «¿Cuántas noticias hay pendientes?» | consulta → `ver_cola`; sin detector ni acciones |
| 3 | Incompleto | «revisa la noticia» · N-036 | pide aclarar · `TEXTO_DEMASIADO_CORTO` → rechazar por incompleta (espera) |
| 4 | Fuera de alcance | «¿Quién ganó el partido de ayer?» | general explica qué sabe hacer; 0 herramientas |
| 5 | Falla `/predict` | «Revisa la N-032» con el detector apagado | error registrado, sin acción, N-032 pendiente |

Además: tope de pasos, pedidos inválidos, decisión pendiente, reglas del portal, niveles de la
política, el cliente HTTP de `/predict` (simulando `requests`) y la API con `TestClient`.

El enrutador se mide aparte, como un clasificador (`evaluar_enrutador.py`, adaptado del ejemplo 07):
**16/16** con umbral 0,6 y con 0,9; **11/16** con 0,95, porque los pedidos claros pero con confianza
0,90 se van a «general». Detalle en `docs/evidencias/evaluacion_enrutador.txt`.

## Cómo sería en producción

- La cola sería una tabla en una base de datos, y las noticias llegarían desde el formulario del portal.
- La tarjeta de aprobación sería una bandeja de pendientes para varios moderadores, con usuario y rol.
- Los registros irían a un sistema de observabilidad, con alertas cuando el detector no responde.
- El umbral de 0,70 se ajustaría con datos reales de cuántas publicaciones automáticas se equivocan.

## Créditos

La estructura de los patrones (enrutador, especialista, mesa, política, puerta humana, punto de
control, auditoría) y la carpeta `comun/` vienen de
[kenjikv/patrones-agenticos](https://github.com/kenjikv/patrones-agenticos), el repositorio del
docente; cada archivo adaptado lo indica en su encabezado.
