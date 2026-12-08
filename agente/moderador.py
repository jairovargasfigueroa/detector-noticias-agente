"""Agente moderador con humano en el circuito (Human in the Loop).

Adaptado de `AgenteReembolsos` (ejemplo 09 de kenjikv/patrones-agenticos). El agente lee
la noticia, la clasifica con el /predict real y propone una acción. Las acciones de poco
riesgo las ejecuta solo; cuando la política dice APROBAR, se detiene y el admin decide:
aprobar, corregir (cambiar la acción) o rechazar. Si nadie puede decidir ahora (la web),
guarda su estado en disco y termina; `reanudar` lo retoma con la decisión.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from agente.auditoria import Auditoria
from agente.politica_aprobacion import Nivel, PoliticaAprobacion
from agente.puerta_humana import Decision, Llamada, PuertaHumana
from agente.punto_de_control import PuntoDeControl
from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, resultado_herramienta, texto_de

SISTEMA = """Eres el moderador del portal comunitario de noticias. Los usuarios envían noticias y
tú decides qué pasa con cada una, con ayuda del detector de noticias falsas.
Si el pedido no dice qué noticia revisar ni pide revisar las pendientes, no uses herramientas:
pide al admin el id de la noticia (formato N-000).
Para cada noticia que te pidan revisar:
1. Léela con ver_noticia (o ver_cola si te piden revisar las pendientes; como máximo 5 por pedido).
2. Clasifícala SIEMPRE con clasificar_noticia antes de cualquier acción. No adivines la clase.
3. Decide con el resultado del detector (la probabilidad es la de la clase que eligió):
   - verdadera con probabilidad 0,70 o más -> publicar_noticia.
   - verdadera con probabilidad menor a 0,70 -> marcar_dudosa, con el motivo.
   - falsa con probabilidad 0,60 o más -> rechazar_noticia, con el motivo.
   - falsa con probabilidad menor a 0,60 -> marcar_dudosa, con el motivo.
   - si el detector dice que el texto no es válido (por ejemplo, demasiado corto)
     -> rechazar_noticia por incompleta.
4. Si el servicio de predicción falla, NO tomes ninguna acción sobre esa noticia: queda
   pendiente. Dilo en tu resumen.
5. Antes de llamar a publicar_noticia, marcar_dudosa o rechazar_noticia, escribe una frase
   corta con la razón (clase, probabilidad y regla que aplicas): el admin la lee si debe aprobar.
Algunas acciones las revisa una persona (el admin). Si el admin rechaza o corrige una acción,
acátalo en este pedido: no la repitas ni la reemplaces por otra acción sobre la misma noticia.
Si en un pedido nuevo el admin te vuelve a pedir revisar esa noticia, aplica las reglas de
siempre y propón la acción que corresponda: volverá a pasar por su aprobación.
Tu última respuesta la lee el admin: un resumen corto, una línea por noticia, con la clase,
la probabilidad y lo que pasó."""

RECHAZO = (
    "El admin ({revisor}) RECHAZÓ esta acción y no se ejecutó. Motivo: {motivo}. "
    "No la intentes de nuevo ni por otra vía; la noticia queda pendiente."
)
LIMITE_CONTEXTO = 600  # caracteres de cada lectura que se muestran al admin


@dataclass
class Resultado:
    """Cómo terminó: 'terminado', 'en_espera' (pausa duradera) o 'tope'."""

    estado: str
    respuesta: str
    pendiente: Llamada | None = None
    contexto: dict[str, str] = field(default_factory=dict)


class AgenteModerador:
    """Bucle de herramientas que consulta la política antes de cada acción."""

    def __init__(
        self,
        cliente: Any,
        registro: RegistroHerramientas,
        politica: PoliticaAprobacion,
        puerta: PuertaHumana,
        auditoria: Auditoria,
        traza: Traza,
        punto_de_control: PuntoDeControl | None = None,
        max_pasos: int = 10,
        modelo: str | None = None,
    ) -> None:
        self.nombre = "moderador"
        self.cliente = cliente
        self.registro = registro
        self.politica = politica
        self.puerta = puerta
        self.auditoria = auditoria
        self.traza = traza
        self.punto_de_control = punto_de_control
        self.max_pasos = max_pasos
        self.modelo = modelo or cliente.config.modelo
        self.mensajes: list[dict] = []
        # Lo que verá el admin al decidir: el pedido y los datos que el agente leyó.
        self.contexto: dict[str, str] = {}
        # Para el registro del pedido (agente.jsonl): cada herramienta con su resultado.
        self.herramientas_usadas: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ #
    # Entradas públicas
    # ------------------------------------------------------------------ #
    def atender(self, mensaje: str, indicacion: str | None = None) -> Resultado:
        """Atiende un pedido nuevo del admin desde cero (la mesa ya mostró el pedido en la traza)."""
        self.mensajes = [{"role": "user", "content": mensaje}]
        self.contexto = {"Pedido del admin": mensaje}
        return self._bucle()

    def reanudar(self, decision: Decision | None = None) -> Resultado:
        """Retoma una conversación en pausa aplicando la decisión humana que faltaba."""
        estado = self.punto_de_control.cargar()
        self.mensajes = estado["mensajes"]  # dicts guardados; vuelven a la API tal cual
        self.contexto = estado["contexto"]
        resultados = estado["resultados_listos"]
        primera, *resto = estado["llamadas_pendientes"]
        self.traza.nota("Reanudando:", f"conversación en pausa desde {estado['guardado_en']}")

        decision = decision or self.puerta.pedir(primera, self.contexto)
        if decision is None:
            return Resultado("en_espera", "La decisión del admin sigue pendiente.", primera, self.contexto)
        resultados.append(self._aplicar_decision(primera, decision))
        en_espera = self._atender_llamadas(resto, resultados)
        if en_espera is not None:
            return en_espera

        self.punto_de_control.borrar()
        self.mensajes.append({"role": "user", "content": resultados})  # un solo mensaje
        return self._bucle()

    # ------------------------------------------------------------------ #
    # El patrón
    # ------------------------------------------------------------------ #
    def _bucle(self) -> Resultado:
        """Pide al modelo el siguiente paso hasta que responda sin herramientas."""
        for paso in range(1, self.max_pasos + 1):
            self.traza.seccion(f"Paso {paso}")
            respuesta = self.cliente.completar(
                self.mensajes, sistema=SISTEMA, herramientas=self.registro.a_api(), modelo=self.modelo
            )
            self.mensajes.append({"role": "assistant", "content": respuesta.content})
            pensamientos = pensamientos_de(respuesta)
            for pensamiento in pensamientos:
                self.traza.pensamiento(pensamiento)

            llamadas = [Llamada.de_bloque(b) for b in llamadas_de(respuesta)]
            if not llamadas:
                texto = texto_de(respuesta)
                self.traza.respuesta(texto, titulo="Resumen del moderador")
                return Resultado("terminado", texto)

            razones = "\n".join([*pensamientos, texto_de(respuesta)]).strip()
            if razones:  # si el modelo no explicó nada en este paso, no se muestra una razón vieja
                self.contexto["Por qué lo propone el agente"] = razones
            else:
                self.contexto.pop("Por qué lo propone el agente", None)
            resultados: list[dict] = []
            en_espera = self._atender_llamadas(llamadas, resultados)
            if en_espera is not None:
                return en_espera
            self.mensajes.append({"role": "user", "content": resultados})  # un solo mensaje

        aviso = (f"Se alcanzó el tope de {self.max_pasos} pasos; las noticias sin resolver "
                 "quedan pendientes para revisión del admin.")
        self.traza.nota("Tope:", aviso, estilo="red")
        return Resultado("tope", aviso)

    def _atender_llamadas(self, llamadas: list[Llamada], resultados: list[dict]) -> Resultado | None:
        """Pasa cada llamada por la política. Devuelve un Resultado solo si hay que pausar."""
        for i, llamada in enumerate(llamadas):
            nivel = self.politica.evaluar(llamada.nombre, llamada.entrada)
            self.traza.accion(f"{llamada.nombre} · {nivel.value}", llamada.entrada)
            if nivel is not Nivel.APROBAR:
                resultados.append(self._ejecutar(llamada, nivel))
                continue
            decision = self.puerta.pedir(llamada, self.contexto)
            if decision is None:  # nadie puede decidir ahora: pausa duradera
                return self._pausar(llamadas[i:], resultados)
            resultados.append(self._aplicar_decision(llamada, decision))
        return None

    def _aplicar_decision(self, llamada: Llamada, decision: Decision) -> dict:
        """Aprobar ejecuta; corregir ejecuta otra acción; rechazar no ejecuta y explica."""
        self.auditoria.registrar("decision", {
            "herramienta": llamada.nombre, "argumentos": llamada.entrada, "decision": decision.tipo,
            "motivo": decision.motivo, "cambios": decision.cambios, "revisor": decision.revisor,
        })
        detalle = f" ({decision.motivo})" if decision.motivo else ""
        self.traza.nota("Decisión del admin:", f"{decision.tipo} por {decision.revisor}{detalle}", "red")

        if decision.tipo == "rechazar":
            self.politica.recordar_rechazo(llamada.nombre, llamada.entrada, decision.motivo)
            texto = RECHAZO.format(revisor=decision.revisor, motivo=decision.motivo or "sin motivo")
            self.traza.observacion(texto)
            self._anotar(llamada, Nivel.APROBAR, texto, False, f"rechazada por {decision.revisor}")
            return resultado_herramienta(llamada.id, texto)
        if decision.tipo == "editar":
            nueva = decision.cambios["accion"]
            entrada = {"id_noticia": llamada.entrada.get("id_noticia")}
            if nueva != "publicar_noticia":
                entrada["motivo"] = decision.motivo or llamada.entrada.get("motivo") or "corregido por el admin"
            nota = (f"El admin ({decision.revisor}) corrigió la acción: en lugar de {llamada.nombre} "
                    f"se ejecutó {nueva}. Motivo: {decision.motivo or 'sin motivo'}. Resultado: ")
            corregida = Llamada(llamada.id, nueva, entrada)
            return self._ejecutar(corregida, Nivel.APROBAR, nota, decision.revisor)
        return self._ejecutar(llamada, Nivel.APROBAR, f"Aprobado por {decision.revisor}. ", decision.revisor)

    def _ejecutar(
        self, llamada: Llamada, nivel: Nivel, nota: str = "", autorizado_por: str = "política"
    ) -> dict:
        """Ejecuta la herramienta, la registra en la auditoría y arma su `tool_result`."""
        texto, es_error = self.registro.ejecutar(llamada.nombre, llamada.entrada)
        self.traza.observacion(texto, es_error)
        if nivel is Nivel.NOTIFICAR:
            self.traza.nota("Aviso al admin:", f"{llamada.nombre} se ejecutó sin pausa (nivel notificar).")
        if nivel is Nivel.AUTOMATICO and not es_error:
            clave = f"{llamada.nombre} {json.dumps(llamada.entrada, ensure_ascii=False)}"
            self.contexto[clave] = texto[:LIMITE_CONTEXTO]
        if nivel is not Nivel.AUTOMATICO:  # la auditoría guarda solo las acciones
            self.auditoria.registrar("ejecutada", {
                "herramienta": llamada.nombre, "argumentos": llamada.entrada, "nivel": nivel.value,
                "autorizado_por": autorizado_por, "resultado": texto, "es_error": es_error,
            })
        self._anotar(llamada, nivel, texto, es_error, autorizado_por)
        return resultado_herramienta(llamada.id, nota + texto, es_error)

    def _anotar(self, llamada: Llamada, nivel: Nivel, texto: str, es_error: bool, autorizado_por: str) -> None:
        """Guarda la llamada para el registro del pedido (recorta lecturas largas)."""
        self.herramientas_usadas.append({
            "herramienta": llamada.nombre, "entrada": llamada.entrada, "nivel": nivel.value,
            "autorizado_por": autorizado_por, "resultado": texto[:300], "es_error": es_error,
        })

    def _pausar(self, pendientes: list[Llamada], resultados: list[dict]) -> Resultado:
        """Guarda el punto de control y devuelve un resultado 'en espera'."""
        if self.punto_de_control is None:
            raise RuntimeError("Para pausar hace falta un PuntoDeControl.")
        self.punto_de_control.guardar(self.mensajes, resultados, pendientes, self.contexto)
        primera = pendientes[0]
        self.auditoria.registrar("pausa", {
            "herramienta": primera.nombre, "argumentos": primera.entrada,
            "nivel": Nivel.APROBAR.value, "punto_de_control": str(self.punto_de_control.ruta),
        })
        self.traza.nota("En pausa:", f"{primera.nombre} espera la decisión del admin", "red")
        self.herramientas_usadas.append({
            "herramienta": primera.nombre, "entrada": primera.entrada, "nivel": Nivel.APROBAR.value,
            "autorizado_por": "", "resultado": "en espera de la decisión del admin", "es_error": False,
        })
        return Resultado("en_espera", f"{primera.nombre} espera la decisión del admin.", primera, self.contexto)
