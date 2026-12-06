// Todas las llamadas HTTP a la API (contrato C8) están en este archivo.
const BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

async function pedir(ruta, opciones) {
  let respuesta;
  try {
    respuesta = await fetch(`${BASE}${ruta}`, opciones);
  } catch {
    throw new Error("No se pudo conectar con la API. ¿Está corriendo uvicorn?");
  }
  const cuerpo = await respuesta.json();
  // La API usa un formato de error único: {"error": {"codigo", "mensaje"}}.
  if (!respuesta.ok) {
    const sinModelo = cuerpo.modelo_cargado === false && "La API está activa, pero no hay modelo entrenado.";
    throw new Error(cuerpo.error?.mensaje ?? (sinModelo || `Error ${respuesta.status}`));
  }
  return cuerpo;
}

export const health = () => pedir("/health");

export const predecir = (texto) =>
  pedir("/predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texto }),
  });

export const metricas = () => pedir("/metrics");

export const predecirLote = (textos) =>
  pedir("/predict/lote", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ textos }),
  });

// ---------------------------------------------------------------------------
// Agente moderador (proyecto final): servicio aparte en el puerto 8001.
// Usa el mismo formato de error {"error": {"codigo", "mensaje"}} que la API del detector.
const AGENTE = import.meta.env.VITE_AGENTE_URL ?? "http://localhost:8001";

async function pedirAgente(ruta, opciones) {
  let respuesta;
  try {
    respuesta = await fetch(`${AGENTE}${ruta}`, opciones);
  } catch {
    throw new Error("No se pudo conectar con el agente. ¿Está corriendo uvicorn agente.servidor:app --port 8001?");
  }
  const cuerpo = await respuesta.json();
  if (!respuesta.ok) throw new Error(cuerpo.error?.mensaje ?? `Error ${respuesta.status}`);
  return cuerpo;
}

const enviarJson = (cuerpo) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(cuerpo),
});

export const estadoAgente = () => pedirAgente("/agente/health");
export const colaAgente = () => pedirAgente("/agente/cola");
export const registrosAgente = (ultimos = 10) => pedirAgente(`/agente/registros?ultimos=${ultimos}`);
export const reiniciarAgente = () => pedirAgente("/agente/reiniciar", { method: "POST" });
export const mensajeAgente = (conversacion, mensaje) =>
  pedirAgente("/agente/mensaje", enviarJson({ conversacion, mensaje }));
// tipo: "aprobar" | "rechazar" | "editar" (corregir; requiere accion)
export const decidirAgente = (conversacion, tipo, motivo, accion = null) =>
  pedirAgente("/agente/decision", enviarJson({ conversacion, tipo, motivo, accion }));
