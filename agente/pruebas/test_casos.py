"""Los cinco casos de la consigna (sección 5), reproducibles y sin red.

Cada prueba fija la entrada (pedido del admin + guion del LLM + detector falso), verifica el
resultado esperado y revisa que quede el registro en agente.jsonl / auditoria.jsonl.
"""

import pytest

from agente.mesa_moderacion import PedidoInvalido
from agente.puerta_humana import Decision
from comun.pruebas import respuesta_herramienta, respuesta_herramientas, respuesta_texto

from .conftest import leer_jsonl, ruta


def revisar(id_noticia, accion, entrada_accion, resumen="Listo."):
    """Guion típico del moderador: leer, clasificar, actuar y resumir."""
    return [
        respuesta_herramienta("ver_noticia", {"id_noticia": id_noticia}, "t1"),
        respuesta_herramienta("clasificar_noticia", {"id_noticia": id_noticia}, "t2"),
        respuesta_herramienta(accion, {"id_noticia": id_noticia, **entrada_accion}, "t3"),
        respuesta_texto(resumen),
    ]


# ---------------------------------------------------------------------- #
# Caso 1 · válido: usa el modelo real (aquí, su predicción fija) y actúa
# ---------------------------------------------------------------------- #
def test_caso1_valido_publica_sin_pausa(armar, tmp_path):
    guion = [ruta("moderador"), *revisar("N-031", "publicar_noticia", {}, "N-031: verdadera 0,89, publicada.")]
    mesa, portal, detector, _ = armar(guion)

    atencion = mesa.atender("Revisa la N-031", "c1")

    assert atencion.estado == "terminado"
    assert atencion.especialista == "moderador"
    assert portal.ver_noticia("N-031")["estado"] == "publicada"
    assert len(detector.llamadas) == 1  # el modelo se usó de verdad en el flujo
    nombres = [h["herramienta"] for h in atencion.herramientas]
    assert nombres == ["ver_noticia", "clasificar_noticia", "publicar_noticia"]
    assert atencion.herramientas[-1]["nivel"] == "notificar"
    registro = leer_jsonl(tmp_path / "logs" / "agente.jsonl")[-1]
    assert registro["ruta"]["especialista"] == "moderador" and registro["estado"] == "terminado"


def test_caso1_falsa_pausa_y_el_admin_aprueba(armar, tmp_path):
    guion = [ruta("moderador"), *revisar("N-033", "rechazar_noticia", {"motivo": "falsa 0,96"}, "N-033 rechazada.")]
    mesa, portal, _, _ = armar(guion)

    atencion = mesa.atender("Revisa la N-033", "c2")
    assert atencion.estado == "en_espera"
    assert atencion.pendiente["herramienta"] == "rechazar_noticia"
    assert portal.ver_noticia("N-033")["estado"] == "pendiente"  # nada se ejecutó todavía
    assert mesa.hay_pendiente("c2")

    final = mesa.decidir("c2", Decision("aprobar"))
    assert final.estado == "terminado"
    assert portal.ver_noticia("N-033")["estado"] == "rechazada"
    eventos = [e["evento"] for e in leer_jsonl(tmp_path / "logs" / "auditoria.jsonl")]
    assert eventos == ["pausa", "decision", "ejecutada"]


def test_caso1_el_admin_corrige_la_accion(armar):
    guion = [ruta("moderador"), *revisar("N-033", "rechazar_noticia", {"motivo": "falsa"})[:3],
             respuesta_texto("N-033 marcada como dudosa por el admin.")]
    mesa, portal, _, _ = armar(guion)
    mesa.atender("Revisa la N-033", "c3")

    mesa.decidir("c3", Decision("editar", "prefiero advertir", {"accion": "marcar_dudosa"}))

    noticia = portal.ver_noticia("N-033")
    assert noticia["estado"] == "dudosa" and noticia["motivo"] == "prefiero advertir"


def test_caso1_el_admin_rechaza_y_el_agente_no_insiste(armar):
    guion = [ruta("moderador"), *revisar("N-033", "rechazar_noticia", {"motivo": "falsa"})[:3],
             # Tras el rechazo, el modelo intenta otra vía: marcar dudosa. Normalmente sería
             # NOTIFICAR, pero la política lo devuelve a revisión.
             respuesta_herramienta("marcar_dudosa", {"id_noticia": "N-033", "motivo": "otra vía"}, "t4")]
    mesa, portal, _, _ = armar(guion)
    mesa.atender("Revisa la N-033", "c4")

    atencion = mesa.decidir("c4", Decision("rechazar", "la reviso yo mañana"))

    assert atencion.estado == "en_espera"  # el nuevo intento vuelve a pedir aprobación
    assert atencion.pendiente["herramienta"] == "marcar_dudosa"
    assert portal.ver_noticia("N-033")["estado"] == "pendiente"


# ---------------------------------------------------------------------- #
# Caso 2 · otra ruta: consulta de solo lectura, sin modelo ni acciones
# ---------------------------------------------------------------------- #
def test_caso2_consulta_no_usa_el_detector(armar):
    guion = [ruta("consulta"), respuesta_herramienta("ver_cola", {"estado": "pendiente"}, "t1"),
             respuesta_texto("Hay 6 noticias pendientes.")]
    mesa, portal, detector, _ = armar(guion)

    atencion = mesa.atender("¿Cuántas noticias hay pendientes?", "c5")

    assert atencion.especialista == "consulta" and atencion.estado == "terminado"
    assert [h["herramienta"] for h in atencion.herramientas] == ["ver_cola"]
    assert detector.llamadas == []
    assert len(portal.ver_cola("pendiente")) == 4


def test_consulta_no_tiene_herramientas_de_accion(armar):
    mesa, *_ = armar([])
    nombres = mesa.especialistas["consulta"].registro.nombres()
    assert set(nombres) == {"ver_cola", "ver_noticia", "buscar_noticias"}


# ---------------------------------------------------------------------- #
# Caso 3 · incompleto: pedido ambiguo y noticia demasiado corta
# ---------------------------------------------------------------------- #
def test_caso3_pedido_ambiguo_pide_aclarar(armar):
    guion = [ruta("moderador", confianza=0.3, motivo="no dice cuál"),
             respuesta_texto("¿Qué noticia quieres que revise? Indica su id, por ejemplo N-031.")]
    mesa, _, detector, cliente = armar(guion)

    atencion = mesa.atender("revisa la noticia", "c6")

    assert atencion.aclaracion is True and atencion.especialista == "general"
    assert atencion.herramientas == [] and detector.llamadas == []
    assert "No adivines" in cliente.llamadas[-1]["sistema"]


def test_caso3_noticia_corta_se_propone_rechazar_por_incompleta(armar):
    guion = [ruta("moderador"),
             respuesta_herramienta("clasificar_noticia", {"id_noticia": "N-036"}, "t1"),
             respuesta_herramienta("rechazar_noticia", {"id_noticia": "N-036", "motivo": "incompleta"}, "t2")]
    mesa, portal, _, _ = armar(guion)

    atencion = mesa.atender("Revisa la N-036", "c7")

    clasificacion = atencion.herramientas[0]
    assert '"valida": false' in clasificacion["resultado"] and "TEXTO_DEMASIADO_CORTO" in clasificacion["resultado"]
    assert atencion.estado == "en_espera"  # rechazar siempre lo aprueba el admin
    assert portal.ver_noticia("N-036")["error_validacion"] == "TEXTO_DEMASIADO_CORTO"


# ---------------------------------------------------------------------- #
# Caso 4 · fuera de alcance
# ---------------------------------------------------------------------- #
def test_caso4_fuera_de_alcance(armar):
    guion = [ruta("general", motivo="deportes"),
             respuesta_texto("Solo puedo ayudarte a moderar noticias del portal.")]
    mesa, _, detector, _ = armar(guion)

    atencion = mesa.atender("¿Quién ganó el partido de ayer?", "c8")

    assert atencion.especialista == "general" and atencion.aclaracion is False
    assert atencion.herramientas == [] and detector.llamadas == []


# ---------------------------------------------------------------------- #
# Caso 5 · falla el servicio de predicción
# ---------------------------------------------------------------------- #
def test_caso5_detector_caido_no_hay_accion(armar, tmp_path):
    guion = [ruta("moderador"),
             respuesta_herramienta("clasificar_noticia", {"id_noticia": "N-032"}, "t1"),
             # Aunque el modelo intentara actuar igual, el portal lo impide.
             respuesta_herramienta("publicar_noticia", {"id_noticia": "N-032"}, "t2"),
             respuesta_texto("El detector no responde: N-032 queda pendiente.")]
    mesa, portal, _, _ = armar(guion, caido=True)

    atencion = mesa.atender("Revisa la N-032", "c9")

    assert atencion.estado == "terminado"
    assert portal.ver_noticia("N-032")["estado"] == "pendiente"
    clasificar, publicar = atencion.herramientas
    assert clasificar["es_error"] and "No se pudo conectar" in clasificar["resultado"]
    assert publicar["es_error"] and "Primero clasifica" in publicar["resultado"]
    registro = leer_jsonl(tmp_path / "logs" / "agente.jsonl")[-1]
    assert registro["herramientas"][0]["es_error"] is True


# ---------------------------------------------------------------------- #
# Límites
# ---------------------------------------------------------------------- #
def test_tope_de_pasos(armar):
    def responder(tipo, mensajes, opciones):
        if tipo == "estructurado":
            return ruta("moderador")
        return respuesta_herramienta("ver_cola", {"estado": "pendiente"}, "t")

    mesa, _, _, cliente = armar(responder=responder)
    atencion = mesa.atender("Revisa las pendientes", "c10")

    assert atencion.estado == "tope"
    assert cliente.uso.llamadas == 1 + 10  # enrutador + max_pasos_moderador


@pytest.mark.parametrize("mensaje,codigo", [("   ", "MENSAJE_VACIO"), ("x" * 1001, "MENSAJE_DEMASIADO_LARGO")])
def test_pedido_invalido_no_llama_al_llm(armar, tmp_path, mensaje, codigo):
    mesa, _, _, cliente = armar([])
    with pytest.raises(PedidoInvalido) as error:
        mesa.atender(mensaje, "c11")
    assert error.value.codigo == codigo
    assert cliente.llamadas == []
    assert leer_jsonl(tmp_path / "logs" / "agente.jsonl")[-1]["evento"] == "pedido_invalido"


def test_no_se_atiende_otro_pedido_con_una_decision_pendiente(armar):
    guion = [ruta("moderador"), *revisar("N-033", "rechazar_noticia", {"motivo": "falsa"})[:3]]
    mesa, *_ = armar(guion)
    mesa.atender("Revisa la N-033", "c12")
    with pytest.raises(PedidoInvalido) as error:
        mesa.atender("Revisa la N-031", "c12")
    assert error.value.codigo == "DECISION_PENDIENTE"


def test_varias_herramientas_en_un_turno(armar):
    guion = [ruta("moderador"),
             respuesta_herramientas([("clasificar_noticia", {"id_noticia": "N-031"}, "a"),
                                     ("clasificar_noticia", {"id_noticia": "N-032"}, "b")]),
             respuesta_herramientas([("publicar_noticia", {"id_noticia": "N-031"}, "c"),
                                     ("marcar_dudosa", {"id_noticia": "N-032", "motivo": "verdadera 0,62"}, "d")]),
             respuesta_texto("Listo.")]
    mesa, portal, _, _ = armar(guion)
    atencion = mesa.atender("Revisa la N-031 y la N-032", "c13")
    assert atencion.estado == "terminado"
    assert portal.ver_noticia("N-031")["estado"] == "publicada"
    assert portal.ver_noticia("N-032")["estado"] == "dudosa"
