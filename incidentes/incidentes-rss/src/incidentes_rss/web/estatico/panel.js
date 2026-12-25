const botonMenu = document.querySelector(".menu-movil");
const navegacion = document.querySelector(".lateral");

function mostrarMenu(abierto) {
  if (!botonMenu || !navegacion) return;
  navegacion.classList.toggle("visible", abierto);
  botonMenu.setAttribute("aria-expanded", String(abierto));
  botonMenu.setAttribute("aria-label", abierto ? "Ocultar navegación" : "Mostrar navegación");
}

botonMenu?.addEventListener("click", () => mostrarMenu(botonMenu.getAttribute("aria-expanded") !== "true"));
document.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape" && botonMenu?.getAttribute("aria-expanded") === "true") {
    mostrarMenu(false);
    botonMenu.focus();
  }
});

function actualizarEditor(editor) {
  const motivo = editor.querySelector("[data-motivo]");
  const modo = editor.querySelector("[data-modo]");
  const otro = editor.querySelector("[data-otro]");
  otro.hidden = motivo.value !== "otro";
  otro.querySelector("input").required = !otro.hidden;
  const valores = editor.querySelector("[data-valores]");
  valores.hidden = modo.value !== "valor";
  valores.querySelectorAll("input, select").forEach((control) => {
    control.disabled = valores.hidden;
    control.required = !valores.hidden;
  });
}

document.querySelectorAll("[data-editor]").forEach((editor) => {
  actualizarEditor(editor);
  editor.addEventListener("change", (evento) => {
    if (evento.target.matches("[data-modo], [data-motivo]")) actualizarEditor(editor);
  });
});

function cargarRevisor() {
  try {
    return localStorage.getItem("abd-revisor") || "";
  } catch {
    return "";
  }
}

const revisores = document.querySelectorAll("[data-revisor]");
revisores.forEach((entrada) => {
  if (!entrada.value) entrada.value = cargarRevisor();
  entrada.addEventListener("input", () => {
    revisores.forEach((otra) => {
      if (otra !== entrada) otra.value = entrada.value;
    });
    try {
      localStorage.setItem("abd-revisor", entrada.value);
    } catch {
      return;
    }
  });
});

function usarPropuesta(boton) {
  const editor = boton.closest(".editor")?.querySelector("[data-editor]");
  if (!editor) return;
  const propuesta = JSON.parse(boton.dataset.propuesta);
  const controles = editor.elements;
  const valor = propuesta.valor_sugerido;
  controles.modo.value = "valor";
  if (typeof valor === "object" && valor) {
    controles.latitud.value = valor.latitud;
    controles.longitud.value = valor.longitud;
    controles.fuente_coordenadas.value = valor.fuente;
    controles.precision.value = valor.precision;
  } else if (controles.valor) {
    controles.valor.value = valor;
  }
  if (!controles.motivo.value) {
    controles.motivo.value = "otro";
    controles.otro_motivo.value = propuesta.motivo;
  }
  if (controles.enlace && controles.evidencia) {
    controles.enlace.value = propuesta.enlace;
    controles.evidencia.value = propuesta.evidencia;
    editor.querySelector("[data-evidencia]").open = true;
  }
  actualizarEditor(editor);
  (controles.valor || controles.latitud)?.focus();
}

document.addEventListener("click", (evento) => {
  const boton = evento.target.closest("[data-propuesta]");
  if (boton) usarPropuesta(boton);
});

function abrirCampo() {
  if (!location.hash.startsWith("#campo-")) return;
  const campo = document.getElementById(location.hash.slice(1));
  if (campo instanceof HTMLDetailsElement) campo.open = true;
}

abrirCampo();
window.addEventListener("hashchange", abrirCampo);

const actualizadorBandeja = document.querySelector("[data-eventos-bandeja]");
if (actualizadorBandeja && "EventSource" in window) {
  const estadoBandeja = document.querySelector("[data-estado-bandeja]");
  estadoBandeja.hidden = false;
  const conexionBandeja = new EventSource(actualizadorBandeja.dataset.eventosBandeja);

  function estadoEnVivo(conectado) {
    estadoBandeja.textContent = conectado ? "En vivo" : "Reconectando…";
    estadoBandeja.classList.toggle("conectada", conectado);
  }

  actualizadorBandeja.addEventListener("htmx:configRequest", (evento) => {
    evento.detail.path = location.pathname + location.search;
  });
  conexionBandeja.addEventListener("open", () => estadoEnVivo(true));
  conexionBandeja.addEventListener("error", () => estadoEnVivo(false));
  conexionBandeja.addEventListener("bandeja", () => {
    window.htmx.trigger(actualizadorBandeja, "bandeja-actualizada");
  });
}
