"""Evalúa el enrutador como un clasificador: exactitud sobre casos etiquetados.

Adaptado de `evaluar_enrutador.py` (ejemplo 07 de kenjikv/patrones-agenticos). Desde la raíz del repo:
    python -m agente.evaluar_enrutador              # umbral de params.yaml (0.6)
    python -m agente.evaluar_enrutador --umbral 0.9

Compara el destino efectivo (la ruta elegida, o general si la confianza no alcanza el
umbral, porque ahí se pide aclarar) con la ruta esperada de `datos/casos_enrutador.json`.
Solo llama al enrutador: no usa el detector ni toca la cola.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from rich.table import Table

from agente.enrutador import Enrutador
from agente.equipo import DESCRIPCION_CONSULTA, DESCRIPCION_GENERAL, DESCRIPCION_MODERADOR
from comun import ClienteLLM, Traza, cargar_config
from src.config import AGENTE

CASOS = Path(__file__).resolve().parent / "datos" / "casos_enrutador.json"
CATALOGO = {"moderador": DESCRIPCION_MODERADOR, "consulta": DESCRIPCION_CONSULTA, "general": DESCRIPCION_GENERAL}


def main() -> None:
    """Clasifica cada caso, imprime la tabla de resultados, la exactitud y los fallos."""
    parser = argparse.ArgumentParser(description="Exactitud del enrutador del moderador de noticias.")
    parser.add_argument("--umbral", type=float, default=AGENTE["umbral_enrutador"], help="Confianza mínima para derivar.")
    args = parser.parse_args()

    cliente = ClienteLLM(cargar_config())
    traza = Traza()
    enrutador = Enrutador(cliente, CATALOGO, umbral=args.umbral)
    casos = json.loads(CASOS.read_text(encoding="utf-8"))

    traza.titulo(f"Evaluación del enrutador · {len(casos)} casos · {enrutador.modelo} · umbral {args.umbral}")
    tabla = Table()
    for columna in ("Mensaje", "Esperada", "Elegida", "Confianza", "Destino", "OK"):
        tabla.add_column(columna)

    fallos = []
    for caso in casos:
        ruta = enrutador.clasificar(caso["mensaje"])
        destino = ruta.especialista if enrutador.es_confiable(ruta) else "general"
        acierto = destino == caso["esperada"]
        if not acierto:
            fallos.append((caso, ruta, destino))
        tabla.add_row(caso["mensaje"], caso["esperada"], ruta.especialista, f"{ruta.confianza:.2f}",
                      destino, "sí" if acierto else "[red]NO[/red]")
    traza.consola.print(tabla)

    aciertos = len(casos) - len(fallos)
    traza.nota("Exactitud:", f"{aciertos}/{len(casos)} = {aciertos / len(casos):.0%}")
    for caso, ruta, destino in fallos:
        pista = f" (difícil: {caso['dificil']})" if "dificil" in caso else ""
        traza.nota("Fallo:", f"«{caso['mensaje']}» esperaba {caso['esperada']}, fue a {destino} "
                             f"· motivo: {ruta.motivo}{pista}", estilo="red")
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
