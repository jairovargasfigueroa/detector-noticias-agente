"""Diagrama de flujo del agente para el informe Word (mismo flujo que la sección 2 del informe)."""
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

LLM = ("#e8eefc", "#2f5bd3")
COD = ("#e3f3ea", "#1f7a4d")
HUM = ("#fbe9e7", "#c2362f")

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


def flecha(a, b, texto=None, dx=0.8, dy=0.0, estilo="-", ha="left"):
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", lw=1.2, color="#444", linestyle=estilo))
    if texto:
        ax.text((a[0] + b[0]) / 2 + dx, (a[1] + b[1]) / 2 + dy, texto, fontsize=7.6, family="Arial",
                color="#333", ha=ha, va="center", style="italic")


caja("A", 50, 79, "Admin en la pestaña Moderación\n(web :5173)", HUM, w=30)
caja("V", 50, 68, "Validar pedido\n(vacío · largo · decisión pendiente)", COD, w=30)
caja("X", 86, 68, "Inválido: 422 / 409\nse registra, no llega al LLM", COD, w=24)
caja("R", 50, 57, "Enrutador (Haiku)\nespecialista + confianza + motivo", LLM, w=30)
caja("M", 16, 44, "Moderador (Sonnet)\nbucle de herramientas · máx. 10", LLM, w=24)
caja("C", 42, 44, "Consulta\nsolo lectura: ver_cola…", LLM, w=20)
caja("G2", 64, 44, "General\nexplica qué sabe hacer", LLM, w=18)
caja("G1", 86, 44, "General\npide aclarar (id)", LLM, w=18)
caja("T", 16, 32, "clasificar_noticia\n(Tool use, HTTP · 10 s)", COD, w=24)
caja("D", 16, 21, "Detector /predict :8000\n(modelo del proyecto 1)", COD, w=24)
caja("E", 16, 10.5, "No responde: error,\nsin acción, queda pendiente", COD, w=24)
caja("Q", 50, 32, "Política de aprobación\n(en código, no en el prompt)", COD, w=26)
caja("H", 50, 19, "Automático / notificar:\nse ejecuta + auditoría", COD, w=26)
caja("S", 84, 32, "Aprobar: pausa,\nla conversación se guarda en disco", HUM, w=26)
caja("K", 84, 19, "Tarjeta del admin:\nAprobar · Corregir · Rechazar", HUM, w=26)

flecha(borde("A", "abajo"), borde("V", "arriba"), "POST /agente/mensaje")
flecha(borde("V", "der"), borde("X", "izq"), "inválido", dx=-2.2, dy=1.4)
flecha(borde("V", "abajo"), borde("R", "arriba"), "válido")
x, y, w, h = cajas["R"]
bus = 51.5
ax.plot([x, x], [y - h / 2 - 0.3, bus], color="#444", lw=1.2)
ax.plot([16, 86], [bus, bus], color="#444", lw=1.2)
for clave, texto in [("M", "moderar"), ("C", "consultar"), ("G2", "fuera de alcance"), ("G1", "confianza < 0,6")]:
    flecha((cajas[clave][0], bus), borde(clave, "arriba"), texto, dy=0.2)
flecha(borde("M", "abajo"), borde("T", "arriba"), "pide la herramienta", dx=-0.8, ha="right")
flecha(borde("T", "abajo"), borde("D", "arriba"))
flecha(borde("D", "abajo"), borde("E", "arriba"), "falla")
mx, my, mw, mh = cajas["M"]
flecha((mx + 8, my - mh / 2 - 0.3), borde("Q", "izq"))
ax.text(30.5, 38.4, "propone publicar / dudosa / rechazar", fontsize=7.6, family="Arial", color="#333",
        va="center", style="italic")
flecha(borde("Q", "abajo"), borde("H", "arriba"), "poco riesgo")
flecha(borde("Q", "der"), borde("S", "izq"), "aprobar", dx=-3, dy=1.4)
flecha(borde("S", "abajo"), borde("K", "arriba"))

# La decisión del admin retoma al moderador (POST /agente/decision).
kx, ky, kw, kh = cajas["K"]
camino = [(kx, ky - kh / 2 - 0.3), (kx, 3.5), (3, 3.5), (3, my), (mx - mw / 2 - 0.3, my)]
ax.plot([p[0] for p in camino[:-1]], [p[1] for p in camino[:-1]], color="#c2362f", lw=1.2, ls="--")
ax.annotate("", xy=camino[-1], xytext=camino[-2], arrowprops=dict(arrowstyle="-|>", lw=1.2, color="#c2362f", ls="--"))
ax.text(50, 2.2, "POST /agente/decision: la decisión del admin retoma la conversación donde quedó",
        fontsize=7.6, family="Arial", color="#c2362f", ha="center", style="italic")

# Leyenda
for i, (color, texto) in enumerate([(LLM, "decide un LLM"), (COD, "código determinista"), (HUM, "interviene la persona")]):
    ax.add_patch(FancyBboxPatch((2, 81 - i * 3), 2.6, 1.8, boxstyle="round,pad=0.1", fc=color[0], ec=color[1]))
    ax.text(5.6, 81.9 - i * 3, texto, fontsize=7.8, family="Arial", va="center")

fig.savefig(sys.argv[1], dpi=200, bbox_inches="tight", facecolor="white")
