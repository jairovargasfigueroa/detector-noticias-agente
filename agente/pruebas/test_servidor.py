"""Pruebas de la API del agente (servidor.py) con TestClient: sin red y sin llave."""

import pytest
from fastapi.testclient import TestClient

from agente import servidor
from agente.equipo import crear_mesa
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_texto

from .conftest import PARAMETROS, DetectorFalso, ruta


def sin_llave():
    raise SystemExit("Falta la llave de Anthropic.")


@pytest.fixture
def api(tmp_path, monkeypatch):
    """La API arrancada sin llave y con sus archivos en tmp_path."""
    monkeypatch.setattr(servidor, "SALIDAS", tmp_path)
    monkeypatch.setattr(servidor, "cargar_config", sin_llave)
    with TestClient(servidor.app) as cliente:
        yield cliente


def conectar_guion(api, tmp_path, respuestas):
    """Reemplaza la mesa por una con el LLM guionizado y el detector falso."""
    mesa, portal = crear_mesa(ClienteGuion(respuestas), PARAMETROS, salidas=tmp_path, detector=DetectorFalso())
    servidor.app.state.mesa, servidor.app.state.portal = mesa, portal


def test_sin_llave_la_cola_se_ve_pero_el_agente_responde_503(api):
    cola = api.get("/agente/cola").json()
    assert [n["id"] for n in cola] == ["N-031", "N-032", "N-033", "N-034", "N-035", "N-036"]
    assert "fuente_corpus" not in cola[0] and "texto" not in cola[0]
    respuesta = api.post("/agente/mensaje", json={"mensaje": "Revisa la N-031"})
    assert respuesta.status_code == 503
    assert respuesta.json()["error"]["codigo"] == "AGENTE_SIN_LLAVE"


def test_flujo_web_pausa_y_decision(api, tmp_path):
    conectar_guion(api, tmp_path, [
        ruta("moderador"),
        respuesta_herramienta("clasificar_noticia", {"id_noticia": "N-033"}, "t1"),
        respuesta_herramienta("rechazar_noticia", {"id_noticia": "N-033", "motivo": "falsa 0,96"}, "t2"),
        respuesta_texto("N-033 quedó dudosa por decisión del admin."),
    ])
    pausa = api.post("/agente/mensaje", json={"conversacion": "demo", "mensaje": "Revisa la N-033"}).json()
    assert pausa["estado"] == "en_espera"
    assert pausa["pendiente"] == {"herramienta": "rechazar_noticia",
                                  "entrada": {"id_noticia": "N-033", "motivo": "falsa 0,96"}}

    otra = api.post("/agente/mensaje", json={"conversacion": "demo", "mensaje": "Revisa la N-031"})
    assert otra.status_code == 409  # primero hay que decidir

    final = api.post("/agente/decision", json={"conversacion": "demo", "tipo": "editar",
                                                "motivo": "mejor advertir", "accion": "marcar_dudosa"}).json()
    assert final["estado"] == "terminado"
    estados = {n["id"]: n["estado"] for n in api.get("/agente/cola").json()}
    assert estados["N-033"] == "dudosa"

    registros = api.get("/agente/registros").json()
    # El pedido rechazado con 409 también queda registrado.
    assert [(r["evento"], r.get("estado")) for r in registros["agente"]] == [
        ("pedido", "en_espera"), ("pedido_invalido", None), ("pedido", "terminado")]
    assert [r["evento"] for r in registros["auditoria"]] == ["pausa", "decision", "ejecutada"]


def test_decision_invalida_y_sin_pendiente(api, tmp_path):
    conectar_guion(api, tmp_path, [])
    mala = api.post("/agente/decision", json={"tipo": "editar", "accion": "borrar"})
    assert mala.status_code == 422 and mala.json()["error"]["codigo"] == "DECISION_INVALIDA"
    nada = api.post("/agente/decision", json={"tipo": "aprobar"})
    assert nada.status_code == 409 and nada.json()["error"]["codigo"] == "SIN_DECISION_PENDIENTE"
    formato = api.post("/agente/mensaje", json={"texto": "hola"})
    assert formato.json()["error"]["codigo"] == "FORMATO_INVALIDO"


def test_reiniciar_vuelve_a_la_cola_original(api, tmp_path):
    portal = servidor.app.state.portal
    portal.guardar_prediccion("N-031", {"clase": "verdadera", "probabilidad": 0.89})
    portal.publicar_noticia("N-031")
    cola = api.post("/agente/reiniciar").json()
    assert all(n["estado"] == "pendiente" for n in cola)
