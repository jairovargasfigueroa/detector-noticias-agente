"""El enrutador: una llamada barata que clasifica el pedido del admin y elige especialista.

Adaptado del ejemplo 07 (Router & Specialists) de kenjikv/patrones-agenticos. No responde
ni usa herramientas; solo decide a quién derivar. Por eso va en el modelo rápido.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# Al ser un Literal, las salidas estructuradas garantizan que elige uno de estos y nada más.
NombreEspecialista = Literal["moderador", "consulta", "general"]

SISTEMA_ENRUTADOR = """Eres el enrutador del panel de moderación de un portal comunitario de noticias.
Lee el pedido del admin y elige el especialista que debe atenderlo. No respondas al admin.

Especialistas:
{catalogo}

Reglas:
- motivo: la categoría detectada en pocas palabras (por ejemplo «revisar N-031»).
- confianza: número entre 0 y 1. Usa menos de 0,5 si el pedido no dice qué hacer o sobre
  qué noticia (por ejemplo «revisa la noticia», «ayuda» o «hazlo»).
- Elige general para saludos, preguntas sobre qué sabe hacer el agente y pedidos que no
  tienen que ver con moderar noticias; no lo uses como comodín."""


class Ruta(BaseModel):
    """Decisión del enrutador: a quién derivar, con cuánta seguridad y por qué."""

    especialista: NombreEspecialista
    confianza: float = Field(description="Entre 0 y 1: qué tan claro es el pedido.")
    motivo: str = Field(description="Categoría detectada en pocas palabras.")


class Enrutador:
    """Clasifica cada pedido con el modelo rápido leyendo las descripciones de los especialistas."""

    def __init__(self, cliente: Any, especialistas_disponibles: dict[str, str], umbral: float = 0.6) -> None:
        """Recibe el cliente LLM, el catálogo nombre -> descripción y el umbral de confianza."""
        self.cliente = cliente
        self.umbral = umbral
        self.modelo = cliente.config.modelo_rapido
        catalogo = "\n".join(f"- {nombre}: {desc}" for nombre, desc in especialistas_disponibles.items())
        self.sistema = SISTEMA_ENRUTADOR.format(catalogo=catalogo)

    def clasificar(self, mensaje: str) -> Ruta:
        """Devuelve la ruta elegida para un pedido (una sola llamada estructurada)."""
        return self.cliente.estructurado(
            Ruta,
            f"Pedido del admin:\n{mensaje}",
            sistema=self.sistema,
            modelo=self.modelo,
            esfuerzo="low",
        )

    def es_confiable(self, ruta: Ruta) -> bool:
        """Dice si la confianza alcanza el umbral; si no, no se adivina: se pide aclarar."""
        return ruta.confianza >= self.umbral
