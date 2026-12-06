"""API REST del agente moderador: un servicio aparte que usa el detector como herramienta.

Levantar (desde la raíz del repo, con el detector ya corriendo en :8000):
    uvicorn agente.servidor:app --reload --port 8001      (documentación en /docs)

La pestaña Moderación del frontend habla con este servicio. Las decisiones del admin
llegan por POST /agente/decision y reanudan la conversación en pausa (Human in the loop).
"""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from agente.auditoria import Auditoria
from agente.detector import Detector
from agente.equipo import DATOS, SALIDAS, crear_mesa
from agente.mesa_moderacion import PedidoInvalido
from agente.portal import Portal
from agente.puerta_humana import Decision
from comun import ClienteLLM, cargar_config
from src.config import AGENTE

VERSION = "1.0.0"


class EntradaMensaje(BaseModel):
    conversacion: str = Field("web", description="Id de la conversación (letras, números, - y _).")
    mensaje: str = Field(description="Pedido del admin, por ejemplo «Revisa la N-031».")


class EntradaDecision(BaseModel):
    conversacion: str = "web"
    tipo: Literal["aprobar", "rechazar", "editar"]
    motivo: str = ""
    accion: str | None = Field(None, description="Solo en 'editar' (corregir): la acción que se ejecuta en su lugar.")


class ErrorAgente(Exception):
    def __init__(self, codigo: str, mensaje: str, status: int) -> None:
        self.codigo, self.mensaje, self.status = codigo, mensaje, status


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Arma el agente una sola vez. Sin llave de Anthropic arranca igual: la cola se puede
    ver, pero /agente/mensaje responde 503."""
    try:
        cliente = ClienteLLM(cargar_config())
    except SystemExit as aviso:  # cargar_config termina el programa si falta la llave
        app.state.sin_llave = str(aviso)
        cliente = None
    if cliente is not None:
        app.state.mesa, app.state.portal = crear_mesa(cliente, AGENTE)
    else:
        app.state.mesa, app.state.portal = None, Portal(DATOS / "cola.json", SALIDAS / "cola.json")
    # Un pedido por vez: el portal y los puntos de control son archivos compartidos.
    app.state.candado = threading.Lock()
    yield


app = FastAPI(title="Agente moderador de noticias", version=VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def error(codigo: str, mensaje: str, status: int) -> JSONResponse:
    """Mismo formato de error que la API del detector: {"error": {"codigo", "mensaje"}}."""
    return JSONResponse(status_code=status, content={"error": {"codigo": codigo, "mensaje": mensaje}})


@app.exception_handler(ErrorAgente)
async def manejar_error_agente(request: Request, exc: ErrorAgente):
    return error(exc.codigo, exc.mensaje, exc.status)


@app.exception_handler(PedidoInvalido)
async def manejar_pedido_invalido(request: Request, exc: PedidoInvalido):
    return error(exc.codigo, exc.mensaje, 409 if exc.codigo.endswith("PENDIENTE") else 422)


@app.exception_handler(RequestValidationError)
async def manejar_formato_invalido(request: Request, exc: RequestValidationError):
    return error("FORMATO_INVALIDO", "El cuerpo no tiene el formato esperado; revisa /docs.", 422)


def mesa_o_503(request: Request):
    if request.app.state.mesa is None:
        raise ErrorAgente("AGENTE_SIN_LLAVE",
                          "Falta ANTHROPIC_API_KEY: copia .env.example como .env y pega tu llave.", 503)
    return request.app.state.mesa


@app.get("/agente/health", summary="Estado del agente y del detector")
def health(request: Request):
    """Dice si el agente tiene llave y si el servicio de predicción responde."""
    detector_ok = Detector(AGENTE["url_detector"], timeout_s=2).disponible()
    return {"status": "ok", "llm": request.app.state.mesa is not None, "detector": detector_ok, "version": VERSION}


@app.get("/agente/cola", summary="Noticias del portal con su estado")
def cola(request: Request):
    portal = request.app.state.portal
    return [
        {k: v for k, v in n.items() if k not in ("texto", "fuente_corpus")} | {"palabras": len(n["texto"].split())}
        for n in portal.noticias.values()
    ]


@app.post("/agente/mensaje", summary="Pedido del admin al agente")
def mensaje(entrada: EntradaMensaje, request: Request):
    """Router -> especialista. Si una acción necesita aprobación, responde estado 'en_espera'."""
    mesa = mesa_o_503(request)
    with request.app.state.candado:
        return mesa.atender(entrada.mensaje, entrada.conversacion).a_dict()


@app.post("/agente/decision", summary="Decisión del admin sobre la acción en pausa")
def decision(entrada: EntradaDecision, request: Request):
    """Aprobar, corregir (editar + accion) o rechazar. Reanuda la conversación en pausa."""
    mesa = mesa_o_503(request)
    try:
        cambios = {"accion": entrada.accion} if entrada.tipo == "editar" else {}
        decision = Decision(entrada.tipo, entrada.motivo, cambios, revisor="admin")
    except ValueError as e:
        raise ErrorAgente("DECISION_INVALIDA", str(e), 422) from e
    with request.app.state.candado:
        return mesa.decidir(entrada.conversacion, decision).a_dict()


@app.get("/agente/registros", summary="Últimas líneas de agente.jsonl y auditoria.jsonl")
def registros(ultimos: int = 20):
    ultimos = max(1, min(ultimos, 200))
    return {
        "agente": Auditoria(SALIDAS / "logs" / "agente.jsonl").leer()[-ultimos:],
        "auditoria": Auditoria(SALIDAS / "logs" / "auditoria.jsonl").leer()[-ultimos:],
    }


@app.post("/agente/reiniciar", summary="Vuelve a la cola original (para la demo)")
def reiniciar(request: Request):
    """Restaura la cola y descarta las acciones en pausa. Los registros no se borran."""
    with request.app.state.candado:
        request.app.state.portal.reiniciar()
        for punto in (SALIDAS / "pendientes").glob("*.checkpoint.json"):
            punto.unlink()
    return cola(request)
