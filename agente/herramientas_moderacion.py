"""Herramientas del agente: leer la cola, clasificar con /predict y moderar.

Cada especialista recibe solo las herramientas de su área (patrón Router):
- `registro_consulta`: solo lecturas, para el especialista de consulta.
- `registro_moderacion`: lecturas + clasificar + las tres acciones, para el moderador.
"""

from __future__ import annotations

from typing import Any

from agente.detector import Detector, ErrorValidacion
from agente.portal import ESTADOS, Portal
from comun import Herramienta, RegistroHerramientas

ID_NOTICIA = {"id_noticia": {"type": "string", "description": "Id de la noticia, formato N-000 (por ejemplo N-031)."}}
MOTIVO = {"motivo": {"type": "string", "description": "Razón de la acción, en una frase."}}
ACCIONES = ("publicar_noticia", "marcar_dudosa", "rechazar_noticia")


def clasificador(portal: Portal, detector: Detector):
    """Crea la función `clasificar_noticia`: llama a /predict y guarda el resultado en el portal."""

    def clasificar_noticia(id_noticia: str) -> dict[str, Any]:
        texto = portal.texto(id_noticia)
        try:
            prediccion = detector.clasificar(texto)
        except ErrorValidacion as error:
            # No es una falla: el detector dice que el texto no sirve. Se guarda para
            # que el agente pueda proponer rechazarla por incompleta.
            portal.guardar_error_validacion(id_noticia, error.codigo)
            return {"id": id_noticia, "valida": False, "codigo": error.codigo, "mensaje": error.mensaje}
        # ServicioNoDisponible no se atrapa: RegistroHerramientas lo devuelve como error
        # (is_error) y no se guarda nada, así que ninguna acción es posible.
        portal.guardar_prediccion(id_noticia, prediccion)
        return {"id": id_noticia, "valida": True, **prediccion}

    return clasificar_noticia


def _lecturas(portal: Portal) -> list[Herramienta]:
    estado = {
        "type": "string",
        "enum": [*ESTADOS, "todas"],
        "description": "Estado de las noticias a listar; 'todas' lista la cola completa.",
    }
    return [
        Herramienta(
            "ver_cola",
            "Lista id, autor, título y estado de las noticias del portal (y su predicción si ya se clasificó).",
            portal.ver_cola,
            {"estado": estado},
        ),
        Herramienta(
            "ver_noticia",
            "Devuelve una noticia completa: texto, autor, fecha de envío, estado y predicción si la hay.",
            portal.ver_noticia,
            ID_NOTICIA,
        ),
        Herramienta(
            "buscar_noticias",
            "Busca noticias por autor y estado.",
            portal.buscar_noticias,
            {"autor": {"type": "string", "description": "Nombre o parte del nombre del autor."}, "estado": estado},
            requeridos=[],
        ),
    ]


def registro_consulta(portal: Portal) -> RegistroHerramientas:
    """Herramientas de solo lectura."""
    return RegistroHerramientas(_lecturas(portal))


def registro_moderacion(portal: Portal, detector: Detector) -> RegistroHerramientas:
    """Lecturas, clasificación con el modelo real y las tres acciones de moderación."""
    return RegistroHerramientas([
        *_lecturas(portal),
        Herramienta(
            "clasificar_noticia",
            "Clasifica la noticia con el detector de noticias falsas (servicio /predict). Devuelve la "
            "clase (falsa o verdadera) y la probabilidad. Es obligatorio antes de cualquier acción.",
            clasificador(portal, detector),
            ID_NOTICIA,
        ),
        Herramienta(
            "publicar_noticia",
            "Publica la noticia en el portal. Si el detector no está muy seguro de que es verdadera, "
            "una persona la revisa antes.",
            portal.publicar_noticia,
            ID_NOTICIA,
        ),
        Herramienta(
            "marcar_dudosa",
            "Publica la noticia con una advertencia de que puede ser falsa o no verificada.",
            portal.marcar_dudosa,
            {**ID_NOTICIA, **MOTIVO},
        ),
        Herramienta(
            "rechazar_noticia",
            "Rechaza la noticia: no se publica. Siempre la revisa una persona antes.",
            portal.rechazar_noticia,
            {**ID_NOTICIA, **MOTIVO},
        ),
    ])
