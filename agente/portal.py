"""El portal comunitario: la cola de noticias que envían los usuarios y su estado.

Es el "mundo" sobre el que actúa el agente (como la Tienda del ejemplo 09 del docente).
Las reglas que no deben depender del modelo viven aquí, en código:

- solo se actúa sobre noticias pendientes;
- no se publica, rechaza ni marca como dudosa una noticia sin clasificarla antes
  (la única excepción: rechazar una noticia que el detector declaró inválida, por ejemplo
  por ser demasiado corta);
- la predicción la guarda el código al llamar a /predict, no la escribe el modelo.

La cola original está en `datos/cola.json` y no se modifica: el estado de trabajo se
guarda en `salidas/cola.json`, y `reiniciar()` vuelve al original.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

ESTADOS = ("pendiente", "publicada", "dudosa", "rechazada")
FORMATO_ID = re.compile(r"^N-\d{3}$")


class Portal:
    """Lee y escribe la cola de noticias del portal."""

    def __init__(self, ruta_original: str | Path, ruta_trabajo: str | Path) -> None:
        self.ruta_original = Path(ruta_original)
        self.ruta = Path(ruta_trabajo)
        if not self.ruta.exists():
            self.reiniciar()
        self.noticias: dict[str, dict] = self._leer()

    # ------------------------------------------------------------------ #
    # Lecturas
    # ------------------------------------------------------------------ #
    def ver_cola(self, estado: str = "pendiente") -> list[dict[str, Any]]:
        """Resumen (id, autor, título, estado) de las noticias en un estado, o de todas."""
        if estado != "todas" and estado not in ESTADOS:
            raise ValueError(f"Estado desconocido: {estado}. Usa uno de {ESTADOS} o 'todas'.")
        return [self._resumen(n) for n in self.noticias.values() if estado in ("todas", n["estado"])]

    def ver_noticia(self, id_noticia: str) -> dict[str, Any]:
        """La noticia completa: texto, autor, estado y, si ya se clasificó, la predicción.

        No incluye `fuente_corpus` (fila y etiqueta real del corpus): es para el informe,
        y el agente no debe ver la respuesta correcta.
        """
        noticia = self._noticia(id_noticia)
        return {k: v for k, v in noticia.items() if k != "fuente_corpus"}

    def buscar_noticias(self, autor: str = "", estado: str = "todas") -> list[dict[str, Any]]:
        """Noticias de un autor (sin distinguir mayúsculas) y en un estado."""
        autor = autor.strip().lower()
        return [
            r for r in self.ver_cola(estado)
            if not autor or autor in r["autor"].lower()
        ]

    def texto(self, id_noticia: str) -> str:
        """Solo el texto, para mandarlo al detector."""
        return self._noticia(id_noticia)["texto"]

    def puede_actuar(self, id_noticia: str, herramienta: str) -> bool:
        """Si la acción pasaría las reglas fijas (sin ejecutarla ni lanzar errores)."""
        try:
            self._para_actuar(id_noticia, permite_invalida=herramienta == "rechazar_noticia")
            return True
        except ValueError:
            return False

    def prediccion(self, id_noticia: str) -> dict | None:
        """La predicción guardada por el código (la política la usa para decidir el nivel)."""
        noticia = self.noticias.get(str(id_noticia))
        return noticia.get("prediccion") if noticia else None

    # ------------------------------------------------------------------ #
    # Lo que guarda la herramienta de clasificación
    # ------------------------------------------------------------------ #
    def guardar_prediccion(self, id_noticia: str, prediccion: dict) -> None:
        """Anota la respuesta real de /predict (clase y probabilidades)."""
        noticia = self._noticia(id_noticia)
        noticia["prediccion"] = prediccion
        noticia["error_validacion"] = None
        self._escribir()

    def guardar_error_validacion(self, id_noticia: str, codigo: str) -> None:
        """Anota que el detector rechazó el texto (por ejemplo TEXTO_DEMASIADO_CORTO)."""
        noticia = self._noticia(id_noticia)
        noticia["prediccion"] = None
        noticia["error_validacion"] = codigo
        self._escribir()

    def recordar_rechazo_humano(self, id_noticia: str, herramienta: str, motivo: str) -> None:
        """Anota que una persona rechazó una acción del agente sobre esta noticia."""
        noticia = self.noticias.get(str(id_noticia))
        if noticia is None:
            return
        noticia.setdefault("rechazos_humanos", []).append({"herramienta": herramienta, "motivo": motivo})
        self._escribir()

    def tiene_rechazo_humano(self, id_noticia: str) -> bool:
        """Si una persona ya rechazó alguna acción sobre la noticia."""
        noticia = self.noticias.get(str(id_noticia))
        return bool(noticia and noticia.get("rechazos_humanos"))

    # ------------------------------------------------------------------ #
    # Acciones (las que pasan por la política de aprobación)
    # ------------------------------------------------------------------ #
    def publicar_noticia(self, id_noticia: str) -> str:
        """Pasa la noticia a 'publicada'. Exige una predicción guardada."""
        noticia = self._para_actuar(id_noticia, permite_invalida=False)
        return self._cambiar_estado(noticia, "publicada", "")

    def marcar_dudosa(self, id_noticia: str, motivo: str) -> str:
        """Pasa la noticia a 'dudosa' (queda visible con una advertencia). Exige predicción."""
        noticia = self._para_actuar(id_noticia, permite_invalida=False)
        return self._cambiar_estado(noticia, "dudosa", motivo)

    def rechazar_noticia(self, id_noticia: str, motivo: str) -> str:
        """Pasa la noticia a 'rechazada'. Exige predicción o un error de validación del detector."""
        noticia = self._para_actuar(id_noticia, permite_invalida=True)
        return self._cambiar_estado(noticia, "rechazada", motivo)

    def reiniciar(self) -> None:
        """Vuelve a la cola original de `datos/` (para la demo y las pruebas)."""
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.ruta_original, self.ruta)
        self.noticias = self._leer()

    # ------------------------------------------------------------------ #
    # Internos
    # ------------------------------------------------------------------ #
    def _noticia(self, id_noticia: str) -> dict:
        """Devuelve la noticia o lanza un error que el modelo podrá leer."""
        id_noticia = str(id_noticia).strip().upper()
        if not FORMATO_ID.match(id_noticia):
            raise ValueError(f"'{id_noticia}' no es un id válido: usa el formato N-000, por ejemplo N-031.")
        if id_noticia not in self.noticias:
            raise ValueError(f"No existe la noticia {id_noticia}.")
        return self.noticias[id_noticia]

    def _para_actuar(self, id_noticia: str, permite_invalida: bool) -> dict:
        """Aplica las reglas fijas antes de cualquier acción."""
        noticia = self._noticia(id_noticia)
        if noticia["estado"] != "pendiente":
            raise ValueError(f"La noticia {noticia['id']} ya está {noticia['estado']}; solo se actúa sobre pendientes.")
        if noticia.get("prediccion"):
            return noticia
        if permite_invalida and noticia.get("error_validacion"):
            return noticia
        raise ValueError(
            f"Primero clasifica la noticia {noticia['id']} con clasificar_noticia: "
            "no se actúa sin el resultado del detector."
        )

    def _cambiar_estado(self, noticia: dict, estado: str, motivo: str) -> str:
        noticia["estado"] = estado
        noticia["motivo"] = motivo
        noticia["moderada_en"] = datetime.now().isoformat(timespec="seconds")
        self._escribir()
        detalle = f" Motivo: {motivo}" if motivo else ""
        return f"La noticia {noticia['id']} quedó {estado}.{detalle}"

    @staticmethod
    def _resumen(noticia: dict) -> dict[str, Any]:
        resumen = {k: noticia[k] for k in ("id", "autor", "titulo", "estado")}
        if noticia.get("prediccion"):
            resumen["prediccion"] = noticia["prediccion"]
        return resumen

    def _leer(self) -> dict[str, dict]:
        lista = json.loads(self.ruta.read_text(encoding="utf-8"))
        return {n["id"]: n for n in lista}

    def _escribir(self) -> None:
        lista = list(self.noticias.values())
        self.ruta.write_text(json.dumps(lista, ensure_ascii=False, indent=2), encoding="utf-8")
