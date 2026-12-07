"""Diagrama de flujo del agente para el informe Word (mismo flujo que la sección 2 del informe)."""
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

LLM = ("#e8eefc", "#2f5bd3")
COD = ("#e3f3ea", "#1f7a4d")
HUM = ("#fbe9e7", "#c2362f")
FIN = ("#eeeeee", "#333333")

fig, ax = plt.subplots(figsize=(10, 8.4))
ax.set_xlim(0, 100)
ax.set_ylim(0, 84)
ax.axis("off")

cajas = {}


def caja(clave, x, y, texto, color, w=22, h=7.2):
    fondo, borde = color
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.25,rounding_size=1.2",
                                fc=fondo, ec=borde, lw=1.4))
    ax.text(x, y, texto, ha="center", va="center", fontsize=8.6, family="Arial", wrap=True)
    cajas[clave] = (x, y, w, h)


def borde(clave, lado):
    x, y, w, h = cajas[clave]
    return {"arriba": (x, y + h / 2 + 0.3), "abajo": (x, y - h / 2 - 0.3),
            "izq": (x - w / 2 - 0.3, y), "der": (x + w / 2 + 0.3, y)}[lado]


def linea(puntos, color="#444", estilo="-"):
    """Tramo sin punta (para flechas con codo)."""
    ax.plot([p[0] for p in puntos], [p[1] for p in puntos], color=color, lw=1.2, ls=estilo)


def flecha(a, b, texto=None, dx=0.8, dy=0.0, estilo="-", ha="left", color="#444"):
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", lw=1.2, color=color, linestyle=estilo))
    if texto:
        ax.text((a[0] + b[0]) / 2 + dx, (a[1] + b[1]) / 2 + dy, texto, fontsize=7.6, family="Arial",
                color="#333", ha=ha, va="center", style="italic")


def nota(x, y, texto, **opc):
    ax.text(x, y, texto, fontsize=7.6, family="Arial", color=opc.pop("color", "#333"), style="italic", **opc)


caja("A", 50, 79, "Admin en la pestaña Moderación\n(web :5173)", HUM, w=30)
caja("V", 50, 68, "Validar pedido\n(vacío · largo · decisión pendiente)", COD, w=30)
caja("X", 86, 68, "Inválido: 422 / 409\nse registra, no llega al LLM", COD, w=24)
caja("R", 50, 57, "Enrutador (Haiku)\nespecialista + confianza + motivo", LLM, w=30)
caja("M", 16, 44, "Moderador (Sonnet)\nbucle de herramientas · máx. 10\ncada resultado vuelve aquí", LLM, w=24, h=8.6)
caja("C", 47, 44, "Consulta\nsolo lectura: ver_cola…\n→ responde y termina", LLM, w=20, h=8.6)
caja("G2", 68, 44, "General\nexplica qué sabe hacer\n→ responde y termina", LLM, w=18, h=8.6)
caja("G1", 88, 44, "General\npide aclarar (id)\n→ responde y termina", LLM, w=18, h=8.6)
caja("T", 16, 32, "clasificar_noticia\n(Tool use, HTTP · 10 s)", COD, w=24)
caja("D", 16, 21, "Detector /predict :8000\n(modelo del proyecto 1)", COD, w=24)
caja("E", 16, 10.5, "No responde: error,\nsin acción, queda pendiente", COD, w=24)
caja("Q", 50, 32, "Política de aprobación\n(en código, no en el prompt)", COD, w=26)
caja("H", 50, 21, "Automático / notificar:\nse ejecuta + auditoría", COD, w=26)
caja("S", 84, 32, "Aprobar: pausa,\nla conversación se guarda en disco", HUM, w=26)
caja("K", 84, 21, "Tarjeta del admin:\nAprobar · Corregir · Rechazar", HUM, w=26)
caja("F", 50, 9.5, "FIN: resumen al admin en la web\nestado terminado · línea en agente.jsonl", FIN, w=31)

flecha(borde("A", "abajo"), borde("V", "arriba"), "POST /agente/mensaje")
flecha(borde("V", "der"), borde("X", "izq"), "inválido", dx=-2.2, dy=1.4)
flecha(borde("V", "abajo"), borde("R", "arriba"), "válido")
x, y, w, h = cajas["R"]
bus = 51.5
linea([(x, y - h / 2 - 0.3), (x, bus)])
linea([(16, bus), (88, bus)])
for clave, texto in [("M", "moderar"), ("C", "consultar"), ("G2", "fuera de alcance"), ("G1", "confianza < 0,6")]:
    flecha((cajas[clave][0], bus), borde(clave, "arriba"), texto, dy=0.2)
flecha(borde("M", "abajo"), borde("T", "arriba"), "pide la herramienta", dx=-0.8, ha="right")
flecha(borde("T", "abajo"), borde("D", "arriba"))
flecha(borde("D", "abajo"), borde("E", "arriba"), "falla")

mx, my, mw, mh = cajas["M"]
borde_m = mx + mw / 2 + 0.3
# Propone una acción: va a la política.
linea([(borde_m, my + 1.8), (33, my + 1.8), (33, 32)])
flecha((33, 32), borde("Q", "izq"))
nota(33.8, 38.1, "propone publicar / dudosa / rechazar", va="center")
# Ya no pide herramientas: escribe el resumen y termina.
linea([(borde_m, my - 1.8), (31, my - 1.8), (31, 9.5)])
flecha((31, 9.5), borde("F", "izq"))
nota(29.9, 24, "ya no pide herramientas", rotation=90, ha="center", va="center")

flecha(borde("Q", "abajo"), borde("H", "arriba"), "poco riesgo")
flecha(borde("Q", "der"), borde("S", "izq"), "aprobar", dx=-3, dy=1.4)
flecha(borde("S", "abajo"), borde("K", "arriba"))

# La decisión del admin retoma al moderador (POST /agente/decision).
kx, ky, kw, kh = cajas["K"]
rojo = "#c2362f"
camino = [(kx, ky - kh / 2 - 0.3), (kx, 3.5), (3, 3.5), (3, my), (mx - mw / 2 - 0.3, my)]
linea(camino[:-1], color=rojo, estilo="--")
flecha(camino[-2], camino[-1], estilo="--", color=rojo)
nota(50, 2.2, "POST /agente/decision: la decisión del admin vuelve al moderador, que retoma la conversación donde quedó",
     color=rojo, ha="center")

# Leyenda
for i, (color, texto) in enumerate([(LLM, "decide un LLM"), (COD, "código determinista"),
                                    (HUM, "interviene la persona"), (FIN, "fin del pedido")]):
    ax.add_patch(FancyBboxPatch((2, 81 - i * 3), 2.6, 1.8, boxstyle="round,pad=0.1", fc=color[0], ec=color[1]))
    ax.text(5.6, 81.9 - i * 3, texto, fontsize=7.8, family="Arial", va="center")

fig.savefig(sys.argv[1], dpi=200, bbox_inches="tight", facecolor="white")
