"""Cliente HTTP del servicio de predicción del proyecto 1 (`POST /predict`).

El agente usa el detector como un servicio aparte, por HTTP, igual que lo usa la página:
no importa su código. Así la herramienta trabaja con el resultado real del modelo y,
si el servicio se cae, el agente lo nota y puede seguir respondiendo (caso de prueba 5).
"""

from __future__ import annotations

from typing import Any

import requests


class ErrorValidacion(Exception):
    """El detector respondió 422: el texto no sirve para clasificar (vacío, corto, largo)."""

    def __init__(self, codigo: str, mensaje: str) -> None:
        super().__init__(f"{codigo}: {mensaje}")
        self.codigo = codigo
        self.mensaje = mensaje


class ServicioNoDisponible(Exception):
    """El detector no respondió, tardó demasiado o no tiene el modelo cargado."""


class Detector:
    """Llama a /predict con un tiempo de espera fijo."""

    def __init__(self, url: str, timeout_s: float = 10) -> None:
        self.url = url.rstrip("/")
        self.timeout_s = timeout_s

    def clasificar(self, texto: str) -> dict[str, Any]:
        """Devuelve clase, probabilidad y probabilidades por clase.

        Se descarta el `preprocesamiento` paso a paso: el agente no lo necesita y
        gastaría tokens.
        """
        try:
            respuesta = requests.post(f"{self.url}/predict", json={"texto": texto}, timeout=self.timeout_s)
        except requests.Timeout as error:
            raise ServicioNoDisponible(
                f"El servicio de predicción no respondió en {self.timeout_s:g} s."
            ) from error
        except requests.ConnectionError as error:
            raise ServicioNoDisponible(
                f"No se pudo conectar con el servicio de predicción en {self.url}."
            ) from error

        if respuesta.status_code == 422:
            error = respuesta.json().get("error", {})
            raise ErrorValidacion(error.get("codigo", "FORMATO_INVALIDO"), error.get("mensaje", ""))
        if respuesta.status_code != 200:
            raise ServicioNoDisponible(
                f"El servicio de predicción respondió {respuesta.status_code}: {respuesta.text[:200]}"
            )

        datos = respuesta.json()
        return {
            "clase": datos["clase"],
            "probabilidad": datos["probabilidad"],
            "probabilidades": datos["probabilidades"],
            "modelo": datos.get("modelo", ""),
        }

    def disponible(self) -> bool:
        """Consulta /health: True si el servicio responde y tiene el modelo cargado."""
        try:
            return requests.get(f"{self.url}/health", timeout=self.timeout_s).status_code == 200
        except requests.RequestException:
            return False
