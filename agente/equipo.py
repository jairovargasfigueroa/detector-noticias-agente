"""Arma el equipo completo: portal, detector, especialistas, moderador y mesa.

Equivale a `crear_especialistas` del ejemplo 07 del docente. Lo usan el servidor web
(servidor.py), la demo de consola (main.py) y las pruebas, para que los tres armen el
agente exactamente igual.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agente.auditoria import Auditoria
from agente.detector import Detector
from agente.enrutador import Enrutador
from agente.especialista import Especialista
from agente.herramientas_moderacion import registro_consulta, registro_moderacion
from agente.mesa_moderacion import MesaModeracion
from agente.moderador import AgenteModerador
from agente.politica_aprobacion import PoliticaAprobacion
from agente.portal import Portal
from agente.puerta_humana import PuertaDiferida, PuertaHumana
from agente.punto_de_control import PuntoDeControl
from comun import Traza

CARPETA = Path(__file__).resolve().parent
DATOS = CARPETA / "datos"
SALIDAS = CARPETA / "salidas"

DESCRIPCION_MODERADOR = ("revisar, clasificar con el detector, publicar, marcar como dudosa o rechazar "
                         "noticias del portal (una por id, como N-031, o las pendientes).")
DESCRIPCION_CONSULTA = ("preguntas sobre la cola sin moderar nada: cuántas hay, cuáles están pendientes, "
                        "qué envió un autor, en qué estado quedó una noticia.")
DESCRIPCION_GENERAL = "saludos, qué sabe hacer el agente y pedidos que no son de moderación de noticias."

INSTRUCCIONES_CONSULTA = """Eres el asistente de consulta del panel de moderación de un portal de noticias.
Respondes preguntas sobre la cola de noticias con tus herramientas de solo lectura.
No puedes publicar, rechazar ni clasificar noticias: si te lo piden, di que lo pidan como
«revisa la N-0XX». Afirma solo lo que confirmen tus herramientas.
Responde en español, en un máximo de 6 líneas."""

INSTRUCCIONES_GENERAL = """Eres el agente del panel de moderación de un portal comunitario de noticias.
Sabes hacer tres cosas: revisar noticias enviadas por los usuarios (clasificarlas con el
detector de noticias falsas y publicarlas, marcarlas como dudosas o rechazarlas, con
aprobación del admin en lo delicado), y responder consultas sobre la cola.
Si el pedido no tiene que ver con eso, dilo con amabilidad y explica qué sí puedes hacer.
No tienes herramientas. Responde en español, en una a tres frases."""


def crear_mesa(
    cliente: Any,
    parametros: dict,
    traza: Traza | None = None,
    puerta: PuertaHumana | None = None,
    salidas: Path = SALIDAS,
    detector: Detector | None = None,
) -> tuple[MesaModeracion, Portal]:
    """Arma la mesa lista para atender. `parametros` es la sección `agente` de params.yaml."""
    traza = traza or Traza(activa=False)
    puerta = puerta or PuertaDiferida()
    salidas = Path(salidas)
    portal = Portal(DATOS / "cola.json", salidas / "cola.json")
    detector = detector or Detector(parametros["url_detector"], parametros["timeout_s"])
    politica = PoliticaAprobacion(portal, parametros["umbral_publicar"])
    auditoria = Auditoria(salidas / "logs" / "auditoria.jsonl")
    bitacora = Auditoria(salidas / "logs" / "agente.jsonl")

    especialistas = {
        "consulta": Especialista(
            "consulta", DESCRIPCION_CONSULTA, INSTRUCCIONES_CONSULTA, registro_consulta(portal),
            cliente.config.modelo_rapido, cliente, traza, esfuerzo="low",
            max_pasos=parametros["max_pasos_consulta"]),
        "general": Especialista(
            "general", DESCRIPCION_GENERAL, INSTRUCCIONES_GENERAL, None,
            cliente.config.modelo_rapido, cliente, traza, esfuerzo="low"),
    }
    herramientas = registro_moderacion(portal, detector)

    def crear_moderador(conversacion: str) -> AgenteModerador:
        punto = PuntoDeControl(salidas / "pendientes" / f"{conversacion}.checkpoint.json")
        # Todo el equipo usa el modelo rápido (Haiku): sigue bien las reglas del prompt y cuesta
        # mucho menos. Las decisiones delicadas no dependen del modelo, sino de la política en código.
        return AgenteModerador(cliente, herramientas, politica, puerta, auditoria, traza, punto,
                               modelo=cliente.config.modelo_rapido,
                               max_pasos=parametros["max_pasos_moderador"])

    catalogo = {"moderador": DESCRIPCION_MODERADOR,
                **{nombre: e.descripcion for nombre, e in especialistas.items()}}
    enrutador = Enrutador(cliente, catalogo, parametros["umbral_enrutador"])
    mesa = MesaModeracion(enrutador, especialistas, crear_moderador, bitacora, traza,
                          parametros["max_chars_mensaje"])
    return mesa, portal
