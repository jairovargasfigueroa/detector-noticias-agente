"""Política de aprobación: decide, con código y sin modelo, cuánto riesgo tiene cada acción.

Adaptada del ejemplo 09 (Human in the loop) de kenjikv/patrones-agenticos. El agente
propone acciones, pero no puede saltarse ni "convencer" a esta clase: no hay prompt de
por medio. Además, el nivel de `publicar_noticia` sale de la predicción que guardó el
código al llamar a /predict, no de lo que el modelo diga que vio.
"""

from __future__ import annotations

from enum import Enum

from agente.portal import Portal


class Nivel(Enum):
    """Los tres niveles de control. Solo el último detiene al agente."""

    AUTOMATICO = "automático"  # se ejecuta sin avisar (lecturas y clasificación)
    NOTIFICAR = "notificar"  # se ejecuta y queda registrado para que el admin lo vea
    APROBAR = "aprobar"  # el agente se detiene hasta que una persona decida


HERRAMIENTAS_DE_LECTURA = {"ver_cola", "ver_noticia", "buscar_noticias", "clasificar_noticia"}
ACCIONES = {"publicar_noticia", "marcar_dudosa", "rechazar_noticia"}


class PoliticaAprobacion:
    """Asigna un nivel de riesgo a cada llamada a herramienta según reglas fijas."""

    def __init__(self, portal: Portal, umbral_publicar: float = 0.70) -> None:
        self.portal = portal
        self.umbral_publicar = umbral_publicar

    def evaluar(self, nombre_herramienta: str, entrada: dict) -> Nivel:
        """Devuelve el nivel de control que corresponde a esta llamada."""
        if nombre_herramienta in HERRAMIENTAS_DE_LECTURA:
            return Nivel.AUTOMATICO
        id_noticia = str(entrada.get("id_noticia", "")).strip().upper()
        # Una acción que el portal va a rechazar igual (sin clasificar, ya moderada, id
        # inexistente) no se le muestra al admin: se deja pasar y el portal devuelve su
        # error al modelo. No tiene sentido pedir aprobación para algo imposible.
        if nombre_herramienta in ACCIONES and not self.portal.puede_actuar(id_noticia, nombre_herramienta):
            return Nivel.NOTIFICAR
        # Si una persona ya rechazó una acción sobre esta noticia, todo lo que el
        # agente intente después sobre ella vuelve a revisión (no insiste por otra vía).
        if self.portal.tiene_rechazo_humano(id_noticia):
            return Nivel.APROBAR
        if nombre_herramienta == "marcar_dudosa":
            return Nivel.NOTIFICAR
        if nombre_herramienta == "publicar_noticia":
            prediccion = self.portal.prediccion(id_noticia)
            if (prediccion and prediccion["clase"] == "verdadera"
                    and prediccion["probabilidad"] >= self.umbral_publicar):
                return Nivel.NOTIFICAR
            return Nivel.APROBAR
        # rechazar_noticia y cualquier herramienta que la política no conozca.
        return Nivel.APROBAR

    def recordar_rechazo(self, nombre_herramienta: str, entrada: dict, motivo: str = "") -> None:
        """Anota un rechazo humano para que el agente no lo esquive con otro intento."""
        self.portal.recordar_rechazo_humano(str(entrada.get("id_noticia", "")).strip().upper(),
                                            nombre_herramienta, motivo)
