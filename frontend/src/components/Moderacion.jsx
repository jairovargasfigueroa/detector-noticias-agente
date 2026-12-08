import { useEffect, useState } from "react";
import {
  colaAgente, decidirAgente, estadoAgente, mensajeAgente, registrosAgente, reiniciarAgente,
} from "../api.js";
import { pct } from "../formato.js";

// Pestaña del agente moderador (proyecto final). El admin conversa con el agente; cuando una
// acción necesita aprobación (Human in the loop), aparece la tarjeta para aprobar, corregir o rechazar.

const EJEMPLOS = [
  "Revisa la N-031",
  "Revisa la N-033",
  "¿Cuántas noticias hay pendientes?",
  "revisa la noticia",
  "¿Quién ganó el partido de ayer?",
];
// Cada acción con las palabras que ve el admin y lo que significa para el público.
const ACCIONES = {
  publicar_noticia: { verbo: "publicar", hacerlo: "publicarla", efecto: "se ve normal" },
  marcar_dudosa: { verbo: "marcar como dudosa", hacerlo: "marcarla como dudosa", efecto: "se ve con una advertencia" },
  rechazar_noticia: { verbo: "rechazar", hacerlo: "rechazarla", efecto: "no se publica" },
};
const verbo = (herramienta) => ACCIONES[herramienta]?.verbo ?? herramienta;
const hacerlo = (herramienta) => ACCIONES[herramienta]?.hacerlo ?? herramienta;
// Una conversación por pestaña abierta: el agente guarda su pausa con este id.
const CONVERSACION = `web-${Date.now().toString(36)}`;

export default function Moderacion() {
  const [cola, setCola] = useState([]);
  const [estado, setEstado] = useState(null);
  const [mensaje, setMensaje] = useState("");
  const [historial, setHistorial] = useState([]);
  const [pendiente, setPendiente] = useState(null);
  const [registros, setRegistros] = useState(null);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState("");

  async function refrescar() {
    try {
      const [c, e, r] = await Promise.all([colaAgente(), estadoAgente(), registrosAgente(8)]);
      setCola(c);
      setEstado(e);
      setRegistros(r);
    } catch (e) {
      setError(e.message);
    }
  }

  useEffect(() => { refrescar(); }, []);

  async function ejecutar(etiqueta, llamada) {
    setCargando(true);
    setError("");
    try {
      const atencion = await llamada();
      setHistorial((h) => [...h, { admin: etiqueta, atencion }]);
      setPendiente(atencion.estado === "en_espera" ? atencion : null);
    } catch (e) {
      setError(e.message);
    } finally {
      setCargando(false);
      refrescar();
    }
  }

  function enviar(texto) {
    if (!texto.trim()) return;
    setMensaje("");
    ejecutar(texto, () => mensajeAgente(CONVERSACION, texto));
  }

  function decidir(tipo, motivo, accion) {
    const propuesta = pendiente?.pendiente?.herramienta;
    const etiqueta = tipo === "aprobar" ? `Sí, ${hacerlo(propuesta)}`
      : tipo === "editar" ? `En su lugar, ${hacerlo(accion)}`
      : "No hacer nada, dejarla pendiente";
    ejecutar(`[${etiqueta}${motivo ? ` · ${motivo}` : ""}]`, () => decidirAgente(CONVERSACION, tipo, motivo, accion));
  }

  async function reiniciar() {
    await reiniciarAgente();
    setHistorial([]);
    setPendiente(null);
    refrescar();
  }

  return (
    <>
      <section className="tarjeta">
        <div className="fila" style={{ marginTop: 0 }}>
          <h2 style={{ margin: 0, marginRight: "auto" }}>Cola del portal</h2>
          {estado && (
            <span className="contador" style={{ marginRight: 0 }}>
              Agente {estado.llm ? "listo" : "sin llave"} · detector {estado.detector ? "en línea" : "caído"}
            </span>
          )}
          <button className="ejemplo" onClick={reiniciar}>Reiniciar demo</button>
        </div>
        <TablaCola cola={cola} />
      </section>

      <section className="tarjeta">
        <h2>Habla con el agente</h2>
        <div className="fila" style={{ marginTop: 0, marginBottom: 8 }}>
          {EJEMPLOS.map((e) => (
            <button key={e} className="ejemplo" onClick={() => enviar(e)} disabled={cargando || !!pendiente}>{e}</button>
          ))}
        </div>
        <div className="chat">
          {historial.map((h, i) => <Turno key={i} {...h} />)}
          {cargando && <p className="contador">El agente está trabajando…</p>}
        </div>
        {pendiente && (
          <Aprobacion
            atencion={pendiente}
            noticia={cola.find((n) => n.id === pendiente.pendiente.entrada.id_noticia)}
            onDecidir={decidir}
            cargando={cargando}
          />
        )}
        <form className="fila" onSubmit={(e) => { e.preventDefault(); enviar(mensaje); }}>
          <input
            className="entrada"
            aria-label="Pedido para el agente"
            value={mensaje}
            onChange={(e) => setMensaje(e.target.value)}
            placeholder={pendiente ? "Primero decide la acción pendiente" : "Por ejemplo: Revisa la N-032"}
            disabled={!!pendiente}
            maxLength={1000}
          />
          <button className="primario" disabled={cargando || !!pendiente || !mensaje.trim()}>Enviar</button>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      {registros && <Registros registros={registros} />}
    </>
  );
}

function TablaCola({ cola }) {
  return (
    <div className="tabla-scroll">
      <table className="tabla cola">
        <thead>
          <tr><th>Id</th><th>Título</th><th>Autor</th><th>Detector</th><th>Estado</th></tr>
        </thead>
        <tbody>
          {cola.map((n) => (
            <tr key={n.id}>
              <td>{n.id}</td>
              <td className="texto-corto" title={n.motivo || ""}>{n.titulo}</td>
              <td>{n.autor}</td>
              <td>
                {n.prediccion ? (
                  <span className={`etiqueta ${n.prediccion.clase}`}>{n.prediccion.clase} {pct(n.prediccion.probabilidad)}</span>
                ) : n.error_validacion ? <small>{n.error_validacion}</small> : "—"}
              </td>
              <td><span className={`estado-noticia ${n.estado}`}>{n.estado}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// El modelo a veces escribe **negritas** en Markdown: se muestran como negritas, sin asteriscos.
function ConNegritas({ texto }) {
  return texto.split(/(\*\*[^*]+\*\*)/).map((parte, i) =>
    parte.startsWith("**") && parte.endsWith("**") ? <strong key={i}>{parte.slice(2, -2)}</strong> : parte
  );
}

function Turno({ admin, atencion }) {
  const ruta = atencion.ruta;
  return (
    <div className="turno">
      <p className="burbuja admin">{admin}</p>
      <div className="burbuja agente">
        <p><ConNegritas texto={atencion.respuesta} /></p>
        <div className="chips">
          {ruta && (atencion.aclaracion ? (
            // Con poca confianza el enrutador no decide: lo atiende general, que pide aclarar.
            <span>ruta: {ruta.especialista} ({ruta.confianza.toFixed(2)}, poca confianza) → general pide aclarar</span>
          ) : (
            <span>ruta: {ruta.especialista} · confianza {ruta.confianza.toFixed(2)}</span>
          ))}
          {!ruta && <span>decisión del admin → moderador</span>}
          <span>estado: {atencion.estado}</span>
          <span>{atencion.llamadas_llm} llamadas al LLM</span>
        </div>
        {atencion.herramientas.length > 0 && (
          <details>
            <summary>Herramientas ({atencion.herramientas.length})</summary>
            {atencion.herramientas.map((h, i) => (
              <p key={i} className={`herramienta ${h.es_error ? "con-error" : ""}`}>
                <code>{h.herramienta}</code> {JSON.stringify(h.entrada)} · {h.nivel}
                <br /><small>{h.resultado}</small>
              </p>
            ))}
          </details>
        )}
      </div>
    </div>
  );
}

// Human in the loop: el agente propone una acción y el admin la aprueba, la corrige
// (elige otra acción) o la rechaza (no se hace nada). Por dentro se envía "aprobar",
// "editar" o "rechazar" a /agente/decision; aquí cada opción dice qué le pasa a la noticia.
function Aprobacion({ atencion, noticia, onDecidir, cargando }) {
  const { herramienta, entrada } = atencion.pendiente;
  const [motivo, setMotivo] = useState("");
  const otras = Object.keys(ACCIONES).filter((a) => a !== herramienta);
  // La corrección más común es la intermedia: advertir en vez de borrar o publicar.
  const [accion, setAccion] = useState(otras.includes("marcar_dudosa") ? "marcar_dudosa" : otras[0]);
  const prediccion = noticia?.prediccion;
  return (
    <div className="aprobacion" role="region" aria-label="Aprobación del admin">
      <h3>El agente necesita tu permiso</h3>
      <p className="propuesta">
        Propone <strong>{verbo(herramienta).toUpperCase()}</strong> la noticia <strong>{entrada.id_noticia}</strong>
        {noticia ? <> · «{noticia.titulo}»</> : null}
      </p>
      <p>
        <small>
          {prediccion && <>Detector: <strong>{prediccion.clase} {pct(prediccion.probabilidad)}</strong> · </>}
          {noticia?.error_validacion && <>Detector: <strong>{noticia.error_validacion}</strong> · </>}
          {entrada.motivo ? <>Motivo del agente: {entrada.motivo}</> : null}
        </small>
      </p>
      <details>
        <summary>Ver por qué lo propone</summary>
        {Object.entries(atencion.contexto).map(([k, v]) => (
          <p key={k}><small><strong>{k}</strong><br /><ConNegritas texto={v} /></small></p>
        ))}
      </details>

      <p className="pregunta">¿Qué hago con la noticia?</p>
      <div className="opcion">
        <button className="primario" disabled={cargando} onClick={() => onDecidir("aprobar", motivo)}>
          ✔ Sí, {hacerlo(herramienta)}
        </button>
        <small>Se hace lo que propone el agente: {ACCIONES[herramienta]?.efecto ?? "se ejecuta"}.</small>
      </div>
      <div className="opcion">
        <span>En su lugar,</span>
        <select value={accion} onChange={(e) => setAccion(e.target.value)} aria-label="Otra acción">
          {otras.map((a) => <option key={a} value={a}>{hacerlo(a)} ({ACCIONES[a].efecto})</option>)}
        </select>
        <button className="secundario" disabled={cargando} onClick={() => onDecidir("editar", motivo, accion)}>
          Hacer esto
        </button>
      </div>
      <div className="opcion">
        <button className="secundario" disabled={cargando} onClick={() => onDecidir("rechazar", motivo || "sin motivo")}>
          ✖ No hacer nada
        </button>
        <small>La noticia queda pendiente y el agente no lo vuelve a intentar.</small>
      </div>
      <div className="fila">
        <input
          className="entrada"
          value={motivo}
          onChange={(e) => setMotivo(e.target.value)}
          placeholder="Tu motivo (opcional, queda en la auditoría)"
        />
      </div>
    </div>
  );
}

const hora = (r) => (r.fecha_hora || "").slice(11, 19);
const corto = (texto, n = 50) => (texto.length > n ? `${texto.slice(0, n)}…` : texto);

// Una fila por pedido de agente.jsonl: lo esencial para seguir la demo.
function FilaPedido({ r }) {
  if (r.evento === "pedido_invalido") {
    return (
      <tr className="invalido">
        <td>{hora(r)}</td><td title={r.mensaje}>{corto(r.mensaje)}</td><td>—</td>
        <td>inválido: {r.codigo}</td><td>no llegó al LLM</td><td>—</td>
      </tr>
    );
  }
  const ruta = r.ruta ? `${r.ruta.especialista} (${r.ruta.confianza.toFixed(2)})${r.aclaracion ? " → aclarar" : ""}` : "decisión del admin";
  const herramientas = (r.herramientas || []).map((h) => `${h.herramienta}${h.es_error ? " ✗" : ""}`).join(" → ") || "—";
  return (
    <tr>
      <td>{hora(r)}</td><td title={r.mensaje}>{corto(r.mensaje)}</td><td>{ruta}</td>
      <td>{r.estado}</td><td>{herramientas}</td><td>${(r.costo_usd ?? 0).toFixed(4)}</td>
    </tr>
  );
}

// Una fila por evento de auditoria.jsonl: qué acción, sobre qué noticia y quién la autorizó.
function FilaAuditoria({ r }) {
  const detalle = r.evento === "ejecutada" ? `nivel ${r.nivel} · autorizó: ${r.autorizado_por}`
    : r.evento === "pausa" ? "espera la decisión del admin"
    : `${r.decision}${r.cambios?.accion ? ` → ${r.cambios.accion}` : ""}${r.motivo ? ` · «${r.motivo}»` : ""}`;
  return (
    <tr>
      <td>{hora(r)}</td><td>{r.evento}</td><td>{r.herramienta}</td>
      <td>{r.argumentos?.id_noticia ?? "—"}</td><td>{detalle}</td>
    </tr>
  );
}

function Registros({ registros }) {
  return (
    <section className="tarjeta">
      <details>
        <summary>Registros (agente.jsonl y auditoria.jsonl, últimos 8)</summary>
        <p className="subtitulo">agente.jsonl · un pedido por línea</p>
        <div className="tabla-scroll">
          <table className="tabla registro">
            <thead><tr><th>Hora</th><th>Pedido</th><th>Ruta</th><th>Estado</th><th>Herramientas</th><th>Costo</th></tr></thead>
            <tbody>{registros.agente.map((r, i) => <FilaPedido key={i} r={r} />)}</tbody>
          </table>
        </div>
        <p className="subtitulo">auditoria.jsonl · cada acción y decisión</p>
        <div className="tabla-scroll">
          <table className="tabla registro">
            <thead><tr><th>Hora</th><th>Evento</th><th>Acción</th><th>Noticia</th><th>Detalle</th></tr></thead>
            <tbody>{registros.auditoria.map((r, i) => <FilaAuditoria key={i} r={r} />)}</tbody>
          </table>
        </div>
        <details>
          <summary>Ver las líneas JSON tal como están en los archivos</summary>
          <pre className="registro">{registros.agente.map((r) => JSON.stringify(r)).join("\n") || "(vacío)"}</pre>
          <pre className="registro">{registros.auditoria.map((r) => JSON.stringify(r)).join("\n") || "(vacío)"}</pre>
        </details>
      </details>
    </section>
  );
}
