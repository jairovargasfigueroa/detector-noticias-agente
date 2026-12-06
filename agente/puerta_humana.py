"""La puerta humana: el lugar donde el admin aprueba, corrige o rechaza una acción.

Adaptada del ejemplo 09 de kenjikv/patrones-agenticos. El agente no sabe quién está al
otro lado:
- `PuertaDiferida`: nadie decide ahora. El agente guarda su estado y termina; la decisión
  llega después desde la página web (POST /agente/decision). Es la que usa el servidor.
- `PuertaConsola`: el admin decide en la terminal (demo con main.py).
- `PuertaFija`: una decisión fijada de antemano (pruebas y --decision).

"Corregir" es la decisión `editar`: en lugar de la acción propuesta se ejecuta otra
(por ejemplo, marcar como dudosa en vez de publicar).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel

TIPOS_DE_DECISION = ("aprobar", "rechazar", "editar")
ACCIONES_CORREGIBLES = ("publicar_noticia", "marcar_dudosa", "rechazar_noticia")


@dataclass
class Llamada:
    """Una llamada a herramienta propuesta por el modelo, en forma simple y serializable."""

    id: str
    nombre: str
    entrada: dict[str, Any]

    @classmethod
    def de_bloque(cls, bloque: Any) -> "Llamada":
        """Convierte un bloque `tool_use` de la API en una `Llamada`."""
        return cls(id=bloque.id, nombre=bloque.name, entrada=dict(bloque.input))


@dataclass
class Decision:
    """Lo que decidió la persona. En `editar`, `cambios` trae {"accion": <otra herramienta>}."""

    tipo: str
    motivo: str = ""
    cambios: dict[str, Any] = field(default_factory=dict)
    revisor: str = "admin"

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_DE_DECISION:
            raise ValueError(f"Decisión desconocida: {self.tipo!r}. Usa {TIPOS_DE_DECISION}.")
        if self.tipo == "editar" and self.cambios.get("accion") not in ACCIONES_CORREGIBLES:
            raise ValueError(f"Para corregir indica la nueva acción: una de {ACCIONES_CORREGIBLES}.")

    @classmethod
    def desde_texto(cls, texto: str, motivo: str = "", revisor: str = "admin") -> "Decision":
        """Interpreta `aprobar`, `rechazar` o `editar:marcar_dudosa` (nueva acción)."""
        tipo, _, valor = texto.strip().partition(":")
        cambios = {"accion": valor} if tipo == "editar" else {}
        return cls(tipo=tipo, motivo=motivo, cambios=cambios, revisor=revisor)


class PuertaHumana:
    """Interfaz común: recibe la acción propuesta y su contexto, devuelve la decisión."""

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> Decision | None:
        """Devuelve la decisión, o `None` si nadie puede decidir ahora (pausa duradera)."""
        raise NotImplementedError


class PuertaConsola(PuertaHumana):
    """Muestra la acción en la terminal y espera que el admin escriba su decisión."""

    def __init__(self, revisor: str = "admin") -> None:
        self.revisor = revisor
        self.consola = Console()

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> Decision:
        """Pregunta hasta obtener una respuesta válida. Si se cierra la entrada, rechaza."""
        self.consola.print(panel_de_revision(llamada, contexto))
        try:
            while True:
                opcion = input("[a]probar / [c]orregir / [r]echazar > ").strip().lower()
                if opcion in ("a", "aprobar"):
                    return Decision("aprobar", revisor=self.revisor)
                if opcion in ("r", "rechazar"):
                    motivo = input("Motivo del rechazo > ").strip() or "sin motivo"
                    return Decision("rechazar", motivo=motivo, revisor=self.revisor)
                if opcion in ("c", "corregir"):
                    accion = input(f"Nueva acción {ACCIONES_CORREGIBLES} > ").strip()
                    if accion in ACCIONES_CORREGIBLES:
                        motivo = input("Motivo del cambio > ").strip() or "sin motivo"
                        return Decision("editar", motivo, {"accion": accion}, self.revisor)
                self.consola.print("[red]Opción no válida.[/red]")
        except EOFError:
            return Decision("rechazar", "nadie respondió en la consola", revisor="rechazo por defecto")


class PuertaFija(PuertaHumana):
    """Devuelve siempre la misma decisión. Sirve para `--decision` y para las pruebas."""

    def __init__(self, decision: Decision, mostrar: bool = False) -> None:
        self.decision = decision
        self.mostrar = mostrar
        self.consultas: list[Llamada] = []

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> Decision:
        """Registra que se le consultó y responde con la decisión fijada."""
        self.consultas.append(llamada)
        if self.mostrar:
            Console().print(panel_de_revision(llamada, contexto))
        return self.decision


class PuertaDiferida(PuertaHumana):
    """Nadie decide ahora: le indica al agente que guarde su estado y se detenga."""

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> None:
        """Siempre `None`: la decisión llegará más tarde, desde la página."""
        return None


def panel_de_revision(llamada: Llamada, contexto: dict[str, str]) -> Panel:
    """Arma el panel que ve el admin en la consola: qué quiere hacer el agente y con qué datos."""
    argumentos = json.dumps(llamada.entrada, ensure_ascii=False, indent=2)
    partes = [f"[bold]Acción propuesta:[/bold] {llamada.nombre}\n{escape(argumentos)}"]
    for titulo, texto in contexto.items():
        partes.append(f"[bold]{escape(titulo)}[/bold]\n[dim]{escape(texto[:800])}[/dim]")
    return Panel("\n\n".join(partes), title="Se requiere aprobación del admin", border_style="red")
