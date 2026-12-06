"""Un especialista: su propio prompt, sus propias herramientas y su propio modelo.

Copiado del ejemplo 07 de kenjikv/patrones-agenticos con dos cambios: no recibe un id de
cliente y anota cada herramienta que usa, para el registro del pedido (agente.jsonl).
Aquí se usa para `consulta` (solo lecturas) y `general` (sin herramientas).
"""

from __future__ import annotations

from typing import Any

from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, texto_de

MAX_PASOS = 6
MENSAJE_TOPE = "No pude terminar la consulta en el límite de pasos. Intenta con un pedido más concreto."


class Especialista:
    """Agente pequeño de un área, con un bucle de herramientas acotado."""

    def __init__(
        self,
        nombre: str,
        descripcion: str,
        instrucciones: str,
        registro: RegistroHerramientas | None,
        modelo: str,
        cliente: Any,
        traza: Traza,
        esfuerzo: str | None = None,
        max_pasos: int = MAX_PASOS,
    ) -> None:
        """`descripcion` la lee el enrutador; `instrucciones` es el prompt del especialista."""
        self.nombre = nombre
        self.descripcion = descripcion
        self.instrucciones = instrucciones
        self.registro = registro
        self.modelo = modelo
        self.cliente = cliente
        self.traza = traza
        self.esfuerzo = esfuerzo
        self.max_pasos = max_pasos
        self.herramientas_usadas: list[dict[str, Any]] = []
        self.llego_al_tope = False

    def atender(self, mensaje: str, indicacion: str | None = None) -> str:
        """Responde con un bucle de herramientas de a lo sumo `max_pasos` llamadas.

        `indicacion` es una orden extra de la mesa (por ejemplo, pedir una aclaración).
        """
        self.herramientas_usadas = []
        self.llego_al_tope = False
        sistema = self.instrucciones + (f"\n\n{indicacion}" if indicacion else "")
        herramientas = self.registro.a_api() if self.registro else None
        mensajes: list[dict] = [{"role": "user", "content": mensaje}]

        for _ in range(self.max_pasos):
            respuesta = self.cliente.completar(
                mensajes, sistema=sistema, herramientas=herramientas, modelo=self.modelo, esfuerzo=self.esfuerzo
            )
            for pensamiento in pensamientos_de(respuesta):
                self.traza.pensamiento(pensamiento)

            llamadas = llamadas_de(respuesta)
            if not llamadas:
                return texto_de(respuesta)

            mensajes.append({"role": "assistant", "content": respuesta.content})
            resultados = []
            for llamada in llamadas:
                self.traza.accion(llamada.name, llamada.input)
                resultado = self.registro.resolver(llamada)
                es_error = resultado.get("is_error", False)
                self.traza.observacion(resultado["content"], es_error)
                self.herramientas_usadas.append({
                    "herramienta": llamada.name, "entrada": dict(llamada.input), "nivel": "automático",
                    "autorizado_por": "política", "resultado": resultado["content"][:300], "es_error": es_error,
                })
                resultados.append(resultado)
            mensajes.append({"role": "user", "content": resultados})

        self.llego_al_tope = True
        self.traza.nota("Tope:", f"{self.nombre} alcanzó {self.max_pasos} pasos.", estilo="red")
        return MENSAJE_TOPE
