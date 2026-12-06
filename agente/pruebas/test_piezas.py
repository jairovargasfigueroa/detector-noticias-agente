"""Pruebas de las piezas deterministas: portal, política y cliente HTTP del detector."""

import pytest
import requests

from agente.detector import Detector, ErrorValidacion, ServicioNoDisponible
from agente.equipo import DATOS
from agente.politica_aprobacion import Nivel, PoliticaAprobacion
from agente.portal import Portal
from agente.puerta_humana import Decision


@pytest.fixture
def portal(tmp_path):
    return Portal(DATOS / "cola.json", tmp_path / "cola.json")


# ---------------------------------------------------------------------- #
# Portal: reglas fijas
# ---------------------------------------------------------------------- #
def test_no_se_actua_sin_clasificar(portal):
    with pytest.raises(ValueError, match="Primero clasifica"):
        portal.publicar_noticia("N-031")


def test_id_con_formato_invalido(portal):
    with pytest.raises(ValueError, match="formato N-000"):
        portal.ver_noticia("31")


def test_solo_se_actua_sobre_pendientes(portal):
    portal.guardar_prediccion("N-031", {"clase": "verdadera", "probabilidad": 0.89})
    portal.publicar_noticia("N-031")
    with pytest.raises(ValueError, match="ya está publicada"):
        portal.rechazar_noticia("N-031", "cambio de opinión")


def test_rechazar_una_noticia_invalida_sin_prediccion(portal):
    portal.guardar_error_validacion("N-036", "TEXTO_DEMASIADO_CORTO")
    assert "rechazada" in portal.rechazar_noticia("N-036", "incompleta")
    with pytest.raises(ValueError):  # publicar sigue exigiendo una predicción
        Portal(DATOS / "cola.json", portal.ruta.parent / "otra.json").publicar_noticia("N-036")


def test_el_agente_no_ve_la_etiqueta_real(portal):
    assert "fuente_corpus" not in portal.ver_noticia("N-034")


def test_la_cola_original_no_se_modifica(portal):
    portal.guardar_prediccion("N-031", {"clase": "verdadera", "probabilidad": 0.89})
    portal.publicar_noticia("N-031")
    portal.reiniciar()
    assert portal.ver_noticia("N-031")["estado"] == "pendiente"


# ---------------------------------------------------------------------- #
# Política de aprobación
# ---------------------------------------------------------------------- #
@pytest.mark.parametrize("herramienta", ["ver_cola", "ver_noticia", "buscar_noticias", "clasificar_noticia"])
def test_lecturas_son_automaticas(portal, herramienta):
    assert PoliticaAprobacion(portal).evaluar(herramienta, {"id_noticia": "N-031"}) is Nivel.AUTOMATICO


@pytest.mark.parametrize("prediccion,nivel", [
    ({"clase": "verdadera", "probabilidad": 0.89}, Nivel.NOTIFICAR),
    ({"clase": "verdadera", "probabilidad": 0.62}, Nivel.APROBAR),
    ({"clase": "falsa", "probabilidad": 0.95}, Nivel.APROBAR),
    # Sin predicción, publicar es imposible: no se molesta al admin y el portal da el error.
    (None, Nivel.NOTIFICAR),
])
def test_publicar_depende_de_la_prediccion_guardada(portal, prediccion, nivel):
    if prediccion:
        portal.guardar_prediccion("N-031", prediccion)
    # Aunque el modelo pusiera otra cosa en la entrada, cuenta lo que guardó el código.
    entrada = {"id_noticia": "N-031", "probabilidad": 0.99}
    assert PoliticaAprobacion(portal).evaluar("publicar_noticia", entrada) is nivel


def test_rechazar_siempre_pide_aprobacion_y_dudosa_notifica(portal):
    portal.guardar_prediccion("N-033", {"clase": "falsa", "probabilidad": 0.96})
    politica = PoliticaAprobacion(portal)
    assert politica.evaluar("rechazar_noticia", {"id_noticia": "N-033"}) is Nivel.APROBAR
    assert politica.evaluar("marcar_dudosa", {"id_noticia": "N-033"}) is Nivel.NOTIFICAR


def test_tras_un_rechazo_humano_todo_vuelve_a_revision(portal):
    portal.guardar_prediccion("N-033", {"clase": "falsa", "probabilidad": 0.96})
    politica = PoliticaAprobacion(portal)
    politica.recordar_rechazo("rechazar_noticia", {"id_noticia": "N-033"}, "lo veo yo")
    assert politica.evaluar("marcar_dudosa", {"id_noticia": "N-033"}) is Nivel.APROBAR


def test_accion_imposible_no_molesta_al_admin(portal):
    portal.guardar_prediccion("N-031", {"clase": "verdadera", "probabilidad": 0.89})
    portal.publicar_noticia("N-031")
    assert PoliticaAprobacion(portal).evaluar("rechazar_noticia", {"id_noticia": "N-031"}) is Nivel.NOTIFICAR


def test_herramienta_desconocida_pide_aprobacion(portal):
    assert PoliticaAprobacion(portal).evaluar("borrar_todo", {}) is Nivel.APROBAR


def test_corregir_exige_una_accion_valida():
    with pytest.raises(ValueError):
        Decision("editar", cambios={"accion": "borrar_noticia"})
    assert Decision.desde_texto("editar:marcar_dudosa").cambios == {"accion": "marcar_dudosa"}


# ---------------------------------------------------------------------- #
# Cliente HTTP de /predict (se simula `requests`, sin red)
# ---------------------------------------------------------------------- #
class RespuestaFalsa:
    def __init__(self, status_code, datos):
        self.status_code = status_code
        self._datos = datos
        self.text = str(datos)

    def json(self):
        return self._datos


def test_detector_devuelve_clase_y_probabilidad(monkeypatch):
    datos = {"clase": "verdadera", "probabilidad": 0.5125, "probabilidades": {"falsa": 0.4875, "verdadera": 0.5125},
             "modelo": "regresion_logistica", "preprocesamiento": {"tokens": ["..."]}}
    enviado = {}

    def post(url, json, timeout):
        enviado.update(url=url, json=json, timeout=timeout)
        return RespuestaFalsa(200, datos)

    monkeypatch.setattr(requests, "post", post)
    resultado = Detector("http://localhost:8000/", timeout_s=10).clasificar("texto")
    assert enviado == {"url": "http://localhost:8000/predict", "json": {"texto": "texto"}, "timeout": 10}
    assert resultado["clase"] == "verdadera" and "preprocesamiento" not in resultado


def test_detector_422_es_error_de_validacion(monkeypatch):
    error = {"error": {"codigo": "TEXTO_DEMASIADO_CORTO", "mensaje": "La noticia debe tener al menos 20 palabras."}}
    monkeypatch.setattr(requests, "post", lambda *a, **k: RespuestaFalsa(422, error))
    with pytest.raises(ErrorValidacion) as e:
        Detector("http://x").clasificar("corto")
    assert e.value.codigo == "TEXTO_DEMASIADO_CORTO"


@pytest.mark.parametrize("falla", [requests.ConnectionError("rechazada"), requests.Timeout("lento")])
def test_detector_caido(monkeypatch, falla):
    def post(*a, **k):
        raise falla

    monkeypatch.setattr(requests, "post", post)
    with pytest.raises(ServicioNoDisponible):
        Detector("http://x").clasificar("texto")


def test_detector_sin_modelo_503(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: RespuestaFalsa(503, {"error": {}}))
    with pytest.raises(ServicioNoDisponible, match="503"):
        Detector("http://x").clasificar("texto")
