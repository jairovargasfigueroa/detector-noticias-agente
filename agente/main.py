"""Demo por consola del agente moderador (Router + Human in the loop), como las del docente.

Necesita el detector corriendo (uvicorn api.main:app --port 8000) y la llave en .env.
Ejemplos (desde la raíz del repo):
    python -m agente.main "Revisa la N-031"                    # se publica sola (verdadera 0,89)
    python -m agente.main "Revisa la N-033"                    # pide aprobación por consola
    python -m agente.main "Revisa la N-033" --decision editar:marcar_dudosa --motivo "mejor advertir"
    python -m agente.main "Revisa la N-033" --pausar           # se detiene y guarda el estado
    python -m agente.main --reanudar --decision aprobar        # otro proceso lo retoma
    python -m agente.main "¿Cuántas noticias hay pendientes?"  # otra ruta: consulta
    python -m agente.main --reiniciar                          # vuelve a la cola original
"""

from __future__ import annotations

import argparse

from rich.console import Console

from agente.equipo import crear_mesa
from agente.mesa_moderacion import Atencion, PedidoInvalido
from agente.puerta_humana import Decision, PuertaConsola, PuertaDiferida, PuertaFija
from comun import ClienteLLM, Traza, cargar_config
from src.config import AGENTE

CONVERSACION = "consola"


def mostrar(atencion: Atencion, consola: Console) -> None:
    """Resumen final: ruta, estado y lo que quedó registrado."""
    ruta = atencion.ruta
    camino = (f"Ruta: {ruta['especialista']} (confianza {ruta['confianza']:.2f})" if ruta
              else "Reanudación con la decisión del admin")
    consola.print(
        f"[dim]{camino} · "
        f"estado: {atencion.estado} · {atencion.llamadas_llm} llamadas al LLM · "
        f"≈ ${atencion.costo_usd:.4f} USD · registro en agente/salidas/logs/agente.jsonl[/dim]"
    )
    if atencion.estado == "en_espera":
        consola.print("[yellow]En pausa. Retómalo con:[/yellow] python -m agente.main --reanudar "
                      "--decision aprobar | rechazar | editar:<acción>")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mensaje", nargs="?", help="Pedido del admin")
    parser.add_argument("--decision", help="aprobar | rechazar | editar:<publicar_noticia|marcar_dudosa|rechazar_noticia>")
    parser.add_argument("--motivo", default="", help="Motivo de la decisión")
    parser.add_argument("--pausar", action="store_true", help="No preguntar: guardar el estado y terminar")
    parser.add_argument("--reanudar", action="store_true", help="Retomar la conversación en pausa")
    parser.add_argument("--reiniciar", action="store_true", help="Volver a la cola original")
    args = parser.parse_args()
    consola = Console()

    if args.decision:
        puerta = PuertaFija(Decision.desde_texto(args.decision, args.motivo), mostrar=True)
    elif args.pausar:
        puerta = PuertaDiferida()
    else:
        puerta = PuertaConsola()

    cliente = ClienteLLM(cargar_config())
    traza = Traza()
    mesa, portal = crear_mesa(cliente, AGENTE, traza=traza, puerta=puerta)

    if args.reiniciar:
        portal.reiniciar()
        consola.print("Cola reiniciada: todas las noticias vuelven a 'pendiente'.")
        return

    traza.titulo("Moderador de noticias", "Router & Specialists + Human in the Loop")
    try:
        if args.reanudar:
            decision = Decision.desde_texto(args.decision, args.motivo) if args.decision else None
            if decision is None:  # sin --decision se pregunta por consola
                moderador = mesa.crear_moderador(CONVERSACION)
                estado = moderador.punto_de_control.cargar()
                decision = PuertaConsola().pedir(estado["llamadas_pendientes"][0], estado["contexto"])
            atencion = mesa.decidir(CONVERSACION, decision)
        else:
            if not args.mensaje:
                parser.error("Escribe el pedido, por ejemplo: python -m agente.main \"Revisa la N-031\"")
            atencion = mesa.atender(args.mensaje, CONVERSACION)
    except PedidoInvalido as error:
        consola.print(f"[red]{error.codigo}:[/red] {error.mensaje}")
        return
    traza.uso(cliente.uso)
    mostrar(atencion, consola)


if __name__ == "__main__":
    main()
