"""Diagrama de flujo del agente para el informe Word.

Regla del diagrama: todo camino termina en un FIN; nada queda suelto.
"""
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

LLM = ("#e8eefc", "#2f5bd3")
COD = ("#e3f3ea", "#1f7a4d")
HUM = ("#fbe9e7", "#c2362f")
FIN = ("#eeeeee", "#333333")
GRIS, ROJO = "#444444", "#c2362f"

fig, ax = plt.subplots(figsize=(10, 9.6))
ax.set_xlim(-2, 101)
ax.set_ylim(0, 96)
ax.axis("off")

cajas = {}


def caja(clave, x, y, texto, color, w=20, h=7.6, tam=8.2):
    fondo, borde = color
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.25,rounding_size=1.2",
                                fc=fondo, ec=borde, lw=1.4 if color is not FIN else 1.8))
    ax.text(x, y, texto, ha="center", va="center", fontsize=tam, family="Arial")
    cajas[clave] = (x, y, w, h)


def lado(clave, cual, desplazamiento=0.0):
    """Punto en el borde de una caja (con un margen para que la punta no la tape)."""
    x, y, w, h = cajas[clave]
    return {"arriba": (x + desplazamiento, y + h / 2 + 0.3), "abajo": (x + desplazamiento, y - h / 2 - 0.3),
            "izq": (x - w / 2 - 0.3, y + desplazamiento), "der": (x + w / 2 + 0.3, y + desplazamiento)}[cual]


def camino(puntos, color=GRIS, estilo="-"):
    """Flecha con codos: tramos rectos y punta en el último."""
    xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
    ax.plot(xs[:-1], ys[:-1], color=color, lw=1.2, ls=estilo)
    ax.plot(xs[-2:], ys[-2:], alpha=0)
    ax.annotate("", xy=puntos[-1], xytext=puntos[-2],
                arrowprops=dict(arrowstyle="-|>", lw=1.2, color=color, linestyle=estilo))


def nota(x, y, texto, color="#333", fontsize=7.4, **opc):
    ax.text(x, y, texto, fontsize=fontsize, family="Arial", color=color, style="italic", **opc)


# --- Cajas ------------------------------------------------------------------
caja("A", 50, 90, "Admin en la pestaña Moderación (web :5173)", HUM, w=34, h=6)
caja("V", 50, 80, "Validar pedido\n(vacío · largo · decisión pendiente)", COD, w=30)
caja("X", 86, 80, "FIN: respuesta 422 / 409\nse registra, no llega al LLM", FIN, w=23)
caja("R", 50, 69, "Enrutador (Haiku)\nespecialista + confianza + motivo", LLM, w=30)

caja("M", 14, 57, "Moderador (Sonnet)\nbucle de herramientas\nmáx. 10 pasos", LLM, w=22, h=9)
caja("T", 14, 45, "clasificar_noticia\n(Tool use, HTTP · 10 s)", COD, w=22)
caja("D", 14, 34.5, "Detector /predict :8000\n(modelo del proyecto 1)", COD, w=22)
caja("E", 14, 24, "No responde:\nerror, sin acción", COD, w=22)
caja("Q", 37, 45, "Política de aprobación\n(en código)", COD, w=20)
caja("H", 37, 34.5, "Automático / notificar:\nse ejecuta + auditoría", COD, w=20)
caja("S", 63, 45, "Aprobar: pausa\nconversación\nguardada en disco", HUM, w=20, h=8.4)
caja("K", 63, 34.5, "Tarjeta del admin\nAprobar · Corregir ·\nRechazar", HUM, w=20, h=8.4)

caja("C", 88, 57, "Consulta\nsolo lectura\n(ver_cola…)", LLM, w=18, h=8.4)
caja("G2", 88, 46, "General\nfuera de alcance:\nexplica qué sabe hacer", LLM, w=18, h=8.4)
caja("G1", 88, 35, "General\nconfianza < 0,6:\npide aclarar (id)", LLM, w=18, h=8.4)
caja("F", 88, 10, "FIN: respuesta\nal admin en la web\n+ línea en agente.jsonl", FIN, w=18, h=9)

# --- Entrada y enrutador ------------------------------------------------------
camino([lado("A", "abajo"), lado("V", "arriba")])
nota(51, 85, "POST /agente/mensaje", va="center")
camino([lado("V", "der"), lado("X", "izq")])
nota(66.5, 81.2, "inválido", va="center")
camino([lado("V", "abajo"), lado("R", "arriba")])
nota(51, 74.6, "válido", va="center")

# Enrutador -> moderador (izquierda) y -> consulta / general (derecha)
rx, ry, rw, rh = cajas["R"]
camino([lado("R", "izq"), (14, ry), lado("M", "arriba")])
nota(15, 64.5, "moderar", va="center")
bus_der = 76
ax.plot([rx + rw / 2 + 0.3, bus_der, bus_der], [ry, ry, 35], color=GRIS, lw=1.2)
for clave in ("C", "G2", "G1"):
    camino([(bus_der, cajas[clave][1]), lado(clave, "izq")])
nota(bus_der + 0.6, 65.5, "consultar /\nfuera de alcance /\nconfianza < 0,6", va="center", fontsize=6.8)

# Consulta y general responden y terminan -> FIN
bus_fin = 99.5
for clave in ("C", "G2", "G1"):
    x, y, w, h = cajas[clave]
    ax.plot([x + w / 2 + 0.3, bus_fin], [y, y], color=GRIS, lw=1.2)
camino([(bus_fin, 57), (bus_fin, 10), lado("F", "der")])
nota(bus_fin - 0.6, 22, "responden\ny terminan", ha="right", va="center")

# --- Bucle del moderador -------------------------------------------------------
mx, my, mw, mh = cajas["M"]
der_m = mx + mw / 2 + 0.3
camino([lado("M", "abajo"), lado("T", "arriba")])
nota(13.2, 50.9, "pide herramienta", ha="right", va="center")
camino([lado("T", "abajo"), lado("D", "arriba")])
camino([lado("D", "abajo"), lado("E", "arriba")])
nota(14.8, 29.6, "falla", va="center")

# Propone una acción -> política
camino([(der_m, my - 2.5), (37, my - 2.5), lado("Q", "arriba")])
nota(26, my - 1.5, "propone publicar / dudosa / rechazar", va="center")
camino([lado("Q", "abajo"), lado("H", "arriba")])
nota(37.8, 39.8, "poco riesgo", va="center")
camino([lado("Q", "der"), lado("S", "izq")])
nota(50, 45.8, "aprobar", ha="center", va="bottom")
camino([lado("S", "abajo"), lado("K", "arriba")])

# Ya no pide herramientas -> resumen -> FIN
fin_x = 74.6
camino([(der_m, my + 2.5), (fin_x, my + 2.5), (fin_x, 10), lado("F", "izq")])
nota(40, my + 3.6, "ya no pide herramientas: escribe el resumen", va="center")

# Cada resultado vuelve al moderador como observación
retorno_y, retorno_x = 15, -0.5
for clave, color in (("E", GRIS), ("H", GRIS), ("K", ROJO)):
    x, y, w, h = cajas[clave]
    ax.plot([x, x], [y - h / 2 - 0.3, retorno_y], color=color, lw=1.2, ls="--")
ax.plot([63, retorno_x], [retorno_y, retorno_y], color=GRIS, lw=1.2, ls="--")
camino([(retorno_x, retorno_y), (retorno_x, my), lado("M", "izq")], estilo="--")
nota(31, 12.6, "el resultado vuelve al moderador como observación", ha="center", va="center")
nota(31, 10.4, "(la decisión del admin llega por POST /agente/decision y retoma la conversación)",
     color=ROJO, ha="center", va="center")

# --- Leyenda ----------------------------------------------------------------
for i, (color, texto) in enumerate([(LLM, "decide un LLM"), (COD, "código determinista"),
                                    (HUM, "interviene la persona"), (FIN, "fin del pedido")]):
    ax.add_patch(FancyBboxPatch((-1, 92.5 - i * 2.8), 2.4, 1.6, boxstyle="round,pad=0.1", fc=color[0], ec=color[1]))
    ax.text(2.3, 93.3 - i * 2.8, texto, fontsize=7.6, family="Arial", va="center")

fig.savefig(sys.argv[1], dpi=200, bbox_inches="tight", facecolor="white")
