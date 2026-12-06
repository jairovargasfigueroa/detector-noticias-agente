"""La mesa de moderación: validar -> clasificar -> derivar -> responder -> registrar.

Adaptada de `MesaDeAyuda` (ejemplo 07 de kenjikv/patrones-agenticos). Aquí se juntan los
dos patrones: el enrutador elige el especialista y, si es el moderador, cada acción pasa
por la política de aprobación (Human in the loop). Cada pedido deja una línea en
`agente.jsonl` con la ruta, las herramientas, sus resultados, los errores y el estado.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from agente.auditoria import Auditoria
from agente.enrutador import Enrutador, Ruta
from agente.especialista import Especialista
from agente.moderador import AgenteModerador, Resultado
from agente.puerta_humana import Decision
from comun import Traza

INDICACION_ACLARAR = (
    "La mesa no pudo saber qué pide el admin. No adivines ni uses herramientas: pídele, en una o "
    "dos frases, que indique qué noticia revisar (por ejemplo «revisa la N-031») o qué quiere consultar."
)
FORMATO_CONVERSACION = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class PedidoInvalido(ValueError):
    """El pedido no llega al LLM: vacío, demasiado largo o con una decisión pendiente."""

    def __init__(self, codigo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


@dataclass
class Atencion:
    """Resultado de un pedido: la ruta, quién respondió, qué hizo y en qué estado quedó."""

    conversacion: str
    mensaje: str
    estado: str  # terminado | en_espera | tope | error
    respuesta: str
    ruta: dict | None = None
    especialista: str = ""
    aclaracion: bool = False
    pendiente: dict | None = None  # acción que espera la decisión del admin
    contexto: dict[str, str] = field(default_factory=dict)
    herramientas: list[dict[str, Any]] = field(default_factory=list)
    llamadas_llm: int = 0
    costo_usd: float = 0.0

    def a_dict(self) -> dict[str, Any]:
        return asdict(self)


class MesaModeracion:
    """Coordina al enrutador, a los especialistas y al moderador para cada pedido del admin."""

    def __init__(
        self,
        enrutador: Enrutador,
        especialistas: dict[str, Especialista],
        crear_moderador: Callable[[str], AgenteModerador],
        bitacora: Auditoria,
        traza: Traza,
        max_chars_mensaje: int = 1000,
    ) -> None:
        """`crear_moderador(conversacion)` arma un moderador con el punto de control de esa conversación."""
        self.enrutador = enrutador
        self.especialistas = especialistas
        self.crear_moderador = crear_moderador
        self.bitacora = bitacora
        self.traza = traza
        self.max_chars_mensaje = max_chars_mensaje

    # ------------------------------------------------------------------ #
    # Entradas públicas
    # ------------------------------------------------------------------ #
    def atender(self, mensaje: str, conversacion: str = "consola") -> Atencion:
        """Valida el pedido, lo clasifica, lo deriva y registra el resultado."""
        mensaje = (mensaje or "").strip()
        try:
            self._validar(mensaje, conversacion)
            moderador = self.crear_moderador(conversacion)
            if moderador.punto_de_control.existe():
                raise PedidoInvalido(
                    "DECISION_PENDIENTE",
                    "Hay una acción esperando tu decisión en esta conversación: "
                    "apruébala, corrígela o recházala primero.",
                )
        except PedidoInvalido as error:  # no llega al LLM, pero queda registrado
            self.bitacora.registrar("pedido_invalido", {
                "conversacion": conversacion, "mensaje": mensaje[:200], "codigo": error.codigo,
            })
            raise

        uso = self.enrutador.cliente.uso
        llamadas_antes, costo_antes = uso.llamadas, uso.costo_usd
        atencion = Atencion(conversacion, mensaje, "error", "")
        try:
            self._derivar(mensaje, moderador, atencion)
        except Exception as error:  # el pedido falla, pero queda registrado y la API sigue viva
            atencion.estado = "error"
            atencion.respuesta = f"No pude completar el pedido: {type(error).__name__}: {error}"
            self.traza.nota("Error:", atencion.respuesta, estilo="red")
        return self._cerrar(atencion, llamadas_antes, costo_antes)

    def decidir(self, conversacion: str, decision: Decision) -> Atencion:
        """Aplica la decisión del admin a la acción en pausa y deja que el moderador siga."""
        moderador = self.crear_moderador(conversacion)
        if not moderador.punto_de_control.existe():
            raise PedidoInvalido("SIN_DECISION_PENDIENTE", "No hay ninguna acción esperando decisión en esta conversación.")
        uso = self.enrutador.cliente.uso
        llamadas_antes, costo_antes = uso.llamadas, uso.costo_usd
        atencion = Atencion(conversacion, f"[decisión del admin: {decision.tipo}]", "error", "",
                            especialista=moderador.nombre)
        try:
            self._volcar(moderador.reanudar(decision), moderador, atencion)
        except Exception as error:
            atencion.respuesta = f"No pude continuar después de la decisión: {type(error).__name__}: {error}"
            self.traza.nota("Error:", atencion.respuesta, estilo="red")
        return self._cerrar(atencion, llamadas_antes, costo_antes)

    def hay_pendiente(self, conversacion: str) -> bool:
        return self.crear_moderador(conversacion).punto_de_control.existe()

    # ------------------------------------------------------------------ #
    # El patrón Router
    # ------------------------------------------------------------------ #
    def _derivar(self, mensaje: str, moderador: AgenteModerador, atencion: Atencion) -> None:
        self.traza.entrada(mensaje)
        # 1. Clasificar: una llamada barata con el modelo rápido.
        ruta: Ruta = self.enrutador.clasificar(mensaje)
        atencion.ruta = ruta.model_dump()
        self.traza.nota("Ruta:", f"{ruta.especialista} · confianza {ruta.confianza:.2f} · {ruta.motivo}")

        # 2. Derivar: con poca confianza no se adivina, se pide una aclaración.
        if not self.enrutador.es_confiable(ruta):
            atencion.aclaracion = True
            self.traza.nota("Derivación:", f"confianza bajo {self.enrutador.umbral} -> general pide aclarar", "red")
            self._especialista("general", mensaje, atencion, INDICACION_ACLARAR)
        elif ruta.especialista == "moderador":
            # 3a. El moderador actúa sobre la cola: cada acción pasa por la política (HITL).
            atencion.especialista = moderador.nombre
            self.traza.nota("Especialista:", f"moderador ({moderador.modelo})", estilo="cyan")
            self._volcar(moderador.atender(mensaje), moderador, atencion)
        else:
            # 3b. Consulta (solo lectura) o general (sin herramientas).
            self._especialista(ruta.especialista, mensaje, atencion)

    def _especialista(self, nombre: str, mensaje: str, atencion: Atencion, indicacion: str | None = None) -> None:
        especialista = self.especialistas[nombre]
        self.traza.nota("Especialista:", f"{especialista.nombre} ({especialista.modelo})", estilo="cyan")
        atencion.especialista = especialista.nombre
        atencion.respuesta = especialista.atender(mensaje, indicacion)
        atencion.herramientas = especialista.herramientas_usadas
        atencion.estado = "tope" if especialista.llego_al_tope else "terminado"
        self.traza.respuesta(atencion.respuesta, titulo=f"Respuesta de {especialista.nombre}")

    @staticmethod
    def _volcar(resultado: Resultado, moderador: AgenteModerador, atencion: Atencion) -> None:
        """Copia el resultado del moderador en la atención."""
        atencion.estado = resultado.estado
        atencion.respuesta = resultado.respuesta
        atencion.herramientas = moderador.herramientas_usadas
        if resultado.pendiente is not None:
            atencion.pendiente = {"herramienta": resultado.pendiente.nombre, "entrada": resultado.pendiente.entrada}
            atencion.contexto = resultado.contexto

    # ------------------------------------------------------------------ #
    # Límites y registro
    # ------------------------------------------------------------------ #
    def _validar(self, mensaje: str, conversacion: str) -> None:
        if not FORMATO_CONVERSACION.match(conversacion or ""):
            raise PedidoInvalido("CONVERSACION_INVALIDA", "El id de conversación solo admite letras, números, - y _.")
        if not mensaje:
            raise PedidoInvalido("MENSAJE_VACIO", "Escribe qué quieres que haga el agente.")
        if len(mensaje) > self.max_chars_mensaje:
            raise PedidoInvalido(
                "MENSAJE_DEMASIADO_LARGO", f"El pedido no puede pasar de {self.max_chars_mensaje} caracteres."
            )

    def _cerrar(self, atencion: Atencion, llamadas_antes: int, costo_antes: float) -> Atencion:
        uso = self.enrutador.cliente.uso
        atencion.llamadas_llm = uso.llamadas - llamadas_antes
        atencion.costo_usd = round(uso.costo_usd - costo_antes, 6)
        registro = atencion.a_dict()
        registro.pop("contexto")  # el contexto ya está en el punto de control
        self.bitacora.registrar("pedido", registro)
        return atencion
