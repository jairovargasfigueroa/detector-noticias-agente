"""Piezas comunes de las pruebas del agente: sin red, sin llave y sin el detector levantado.

- El LLM se reemplaza por `ClienteGuion` (de comun/, el doble de prueba del docente).
- El detector se reemplaza por `DetectorFalso`, que devuelve predicciones fijas o falla
  a pedido. El cliente HTTP real (detector.py) se prueba aparte, simulando `requests`.
"""

import json

import pytest

from agente.detector import ErrorValidacion, ServicioNoDisponible
from agente.equipo import crear_mesa
from comun.pruebas import ClienteGuion

PARAMETROS = {
    "url_detector": "http://detector-de-prueba",
    "timeout_s": 10,
    "umbral_enrutador": 0.6,
    "umbral_publicar": 0.70,
    "max_pasos_moderador": 10,
    "max_pasos_consulta": 6,
    "max_chars_mensaje": 1000,
}

# Predicciones reales del modelo de producción para cada noticia de datos/cola.json.
PREDICCIONES = {
    "Moderna": {"clase": "verdadera", "probabilidad": 0.8908},
    "Llegan a México": {"clase": "verdadera", "probabilidad": 0.6166},
    "Alejandra Ávalos": {"clase": "falsa", "probabilidad": 0.9556},
    "Exvicepresidente": {"clase": "verdadera", "probabilidad": 0.9336},
    "Otro fraude": {"clase": "falsa", "probabilidad": 0.523},
}


class DetectorFalso:
    """Imita a `Detector`: responde según el comienzo del texto, o falla si está 'caído'."""

    def __init__(self, caido: bool = False) -> None:
        self.caido = caido
        self.llamadas: list[str] = []

    def clasificar(self, texto: str) -> dict:
        self.llamadas.append(texto[:40])
        if self.caido:
            raise ServicioNoDisponible("No se pudo conectar con el servicio de predicción en http://detector-de-prueba.")
        if len(texto.split()) < 20:
            raise ErrorValidacion("TEXTO_DEMASIADO_CORTO", "La noticia debe tener al menos 20 palabras.")
        for inicio, prediccion in PREDICCIONES.items():
            if texto.startswith(inicio):
                p = prediccion["probabilidad"]
                otra = "falsa" if prediccion["clase"] == "verdadera" else "verdadera"
                return {**prediccion, "probabilidades": {prediccion["clase"]: p, otra: round(1 - p, 4)},
                        "modelo": "regresion_logistica"}
        raise AssertionError(f"Texto sin predicción preparada: {texto[:40]}")


def ruta(especialista: str, confianza: float = 0.95, motivo: str = "prueba") -> dict:
    """Respuesta guionizada del enrutador (salida estructurada)."""
    return {"especialista": especialista, "confianza": confianza, "motivo": motivo}


@pytest.fixture
def armar(tmp_path):
    """Devuelve una función que arma la mesa con un guion y un detector falso."""

    def _armar(respuestas=None, caido=False, responder=None):
        cliente = ClienteGuion(respuestas, responder=responder)
        detector = DetectorFalso(caido=caido)
        mesa, portal = crear_mesa(cliente, PARAMETROS, salidas=tmp_path, detector=detector)
        return mesa, portal, detector, cliente

    return _armar


def leer_jsonl(ruta):
    if not ruta.exists():
        return []
    return [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]
