"use strict";
/* TODOARDUINO · panel de torreta: lógica de la interfaz.
   Vanilla JS, sin dependencias externas (funciona sin internet). */

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];

/* --------------------------------------------------------- utilidades */
async function api(ruta, opciones) {
  const respuesta = await fetch(ruta, Object.assign({
    headers: { "Content-Type": "application/json" },
  }, opciones));
  let cuerpo = null;
  try { cuerpo = await respuesta.json(); } catch { /* respuesta vacía */ }
  if (!respuesta.ok && cuerpo && cuerpo.mensaje) {
    throw new Error(cuerpo.mensaje);
  }
  return cuerpo || {};
}
const POST = (ruta, datos) => api(ruta, { method: "POST", body: JSON.stringify(datos || {}) });
const DELETE = (ruta) => api(ruta, { method: "DELETE" });

let temporizadorToast = null;
function aviso(texto, esError) {
  const toast = $("#toast");
  toast.textContent = texto;
  toast.classList.toggle("error", Boolean(esError));
  toast.classList.remove("oculto");
  clearTimeout(temporizadorToast);
  temporizadorToast = setTimeout(() => toast.classList.add("oculto"), 3800);
}

function lineaTerminal(evento) {
  const terminal = $("#terminal");
  const linea = document.createElement("p");
  const clase = "tipo-" + (evento.tipo || "info");
  linea.innerHTML =
    `<span class="t">[${evento.t}]</span>` +
    `<span class="${clase}">${evento.mensaje.replace(/</g, "&lt;")}</span>`;
  terminal.appendChild(linea);
  if ($("#auto-scroll").checked) terminal.scrollTop = terminal.scrollHeight;
}

/* ----------------------------------------------------------- estado UI */
let ultimoEvento = 0;
let rostrosCache = [];
let modoActual = null;            // manual | auto | paro
let seleccionActual = null;
let registroActivoLocal = false;

function refrescarRostros() {
  return api("/api/rostros").then((lista) => { rostrosCache = lista; pintarZocalos(); });
}

function pintarZocalos() {
  const contenedor = $("#zocalos");
  contenedor.innerHTML = "";
  const MAX = 5;
  $("#contador-zocalos").textContent = `${rostrosCache.length}/${MAX}`;
  const ocupados = new Map(rostrosCache.map((r) => [r.nombre, r]));
  for (let i = 0; i < MAX; i++) {
    const contenedor2 = document.createElement("div");
    contenedor2.className = "zocalo";
    const nombre = [...ocupados.keys()][i];
    const persona = ocupados.get(nombre);
    if (persona) {
      contenedor2.classList.add("zocalo-ocupado");
      if (persona.seleccionada) contenedor2.classList.add("zocalo-seleccionado");
      contenedor2.innerHTML = `
        <div class="zocalo-indice">${i + 1}</div>
        <img class="zocalo-miniatura" alt="Miniatura de ${nombre}"
             src="${persona.miniatura || ""}"
             onerror="this.style.visibility='hidden'">
        <div class="zocalo-datos">
          <div class="zocalo-nombre"><span class="led-zocalo" aria-hidden="true"></span>${nombre}</div>
          <div class="zocalo-meta">${persona.capturas} capturas · ${persona.fecha}</div>
        </div>
        <div class="zocalo-acciones">
          <button class="boton boton-escaso ${persona.seleccionada ? "boton-ambar" : ""}"
                  data-seguir="${nombre}" aria-pressed="${persona.seleccionada}"
                  aria-label="Seguir a ${nombre}">
            ${persona.seleccionada ? "SIGUIENDO" : "SEGUIR"}
          </button>
          <button class="boton boton-escaso boton-rojo" data-eliminar="${nombre}"
                  aria-label="Eliminar a ${nombre}">BORRAR</button>
        </div>`;
    } else {
      contenedor2.classList.add("zocalo-vacio");
      contenedor2.innerHTML = `
        <div class="zocalo-indice">${i + 1}</div>
        <div class="zocalo-miniatura" aria-hidden="true"></div>
        <div class="zocalo-datos">
          <div class="zocalo-nombre zocalo-libre">LIBRE</div>
          <div class="zocalo-meta">zócalo IC vacío</div>
        </div>
        <div class="zocalo-acciones">
          <button class="boton boton-escaso boton-primario" data-registrar="1"
                  ${rostrosCache.length >= MAX ? "disabled title='Memoria llena: elimina un rostro primero'" : ""}
                  aria-label="Registrar rostro nuevo">REGISTRAR</button>
        </div>`;
    }
    contenedor.appendChild(contenedor2);
  }
}

/* eventos de los zócalos (delegación) */
$("#zocalos").addEventListener("click", (ev) => {
  const boton = ev.target.closest("button");
  if (!boton) return;
  if (boton.dataset.registrar && !boton.disabled) abrirModalRegistro();
  if (boton.dataset.seguir) {
    const nombre = boton.dataset.seguir;
    const objetivo = seleccionActual === nombre ? null : nombre;
    POST("/api/seleccion", { nombre: objetivo })
      .then(() => refrescarRostros())
      .catch((e) => aviso(e.message, true));
  }
  if (boton.dataset.eliminar) abrirModalEliminar(boton.dataset.eliminar);
});

/* ------------------------------------------------------- modales */
function abrirModalRegistro() {
  $("#modal-registro-aviso").classList.add("oculto");
  $("#entrada-nombre").value = "";
  $("#modal-registro").classList.remove("oculto");
  $("#entrada-nombre").focus();
}
$("#modal-registro-cancelar").addEventListener("click",
  () => $("#modal-registro").classList.add("oculto"));
$("#entrada-nombre").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") $("#modal-registro-aceptar").click();
});

$("#modal-registro-aceptar").addEventListener("click", () => {
  const nombre = $("#entrada-nombre").value.trim();
  POST("/api/rostros", { nombre }).then((r) => {
    $("#modal-registro").classList.add("oculto");
    registroActivoLocal = true;
    $("#registro-nombre").textContent = nombre;
    $("#registro-overlay").classList.remove("oculto");
  }).catch((e) => {
    const aviso2 = $("#modal-registro-aviso");
    aviso2.textContent = e.message;
    aviso2.classList.remove("oculto");
  });
});

let nombrePendienteEliminar = null;
function abrirModalEliminar(nombre) {
  nombrePendienteEliminar = nombre;
  $("#eliminar-nombre").textContent = nombre;
  $("#modal-eliminar").classList.remove("oculto");
}
$("#modal-eliminar-cancelar").addEventListener("click",
  () => $("#modal-eliminar").classList.add("oculto"));
$("#modal-eliminar-aceptar").addEventListener("click", () => {
  const nombre = nombrePendienteEliminar;
  $("#modal-eliminar").classList.add("oculto");
  DELETE(`/api/rostros/${encodeURIComponent(nombre)}`)
    .then((r) => { aviso(r.mensaje); return refrescarRostros(); })
    .catch((e) => aviso(e.message, true));
});
document.querySelectorAll(".modal").forEach((m) => m.addEventListener(
  "click", (ev) => { if (ev.target === m) m.classList.add("oculto"); }));

/* cancelar registro en curso */
$("#boton-cancelar-registro").addEventListener("click", () => {
  POST("/api/registro/cancelar")
    .then(() => aviso("Registro cancelado"))
    .catch((e) => aviso(e.message, true));
});

/* ------------------------------------------------- control de torreta */
function ponerModo(modo) {
  POST("/api/modo", { modo })
    .then((r) => aviso(r.mensaje))
    .catch((e) => aviso(e.message, true));
}
$("#modo-manual").addEventListener("click", () => ponerModo("manual"));
$("#modo-auto").addEventListener("click", () => ponerModo("auto"));

$$(".boton-cruceta").forEach((b) => b.addEventListener("click", () => {
  POST("/api/torreta", { cmd: b.dataset.cmd })
    .catch((e) => aviso(e.message, true));
}));

/* teclado: flechas mueven la torreta cuando está en manual */
window.addEventListener("keydown", (ev) => {
  if (["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
  const mapa = {
    ArrowUp: "w", ArrowDown: "s", ArrowLeft: "a", ArrowRight: "d",
  };
  if (mapa[ev.key] && modoActual === "manual") {
    ev.preventDefault();
    POST("/api/torreta", { cmd: mapa[ev.key] }).catch(() => {});
  }
});

$("#boton-centrar").addEventListener("click", () => {
  POST("/api/torreta", { cmd: "c" }).catch((e) => aviso(e.message, true));
});
$("#boton-paro").addEventListener("click", () => ponerModo("paro"));

/* deslizadores con limitación de frecuencia */
let temporizadorPan = null, temporizadorTilt = null;
$("#deslizador-pan").addEventListener("input", (ev) => {
  $("#valor-pan").textContent = ev.target.value;
  clearTimeout(temporizadorPan);
  temporizadorPan = setTimeout(() => {
    POST("/api/torreta", {
      pan: Number(ev.target.value), tilt: Number($("#deslizador-tilt").value),
    }).catch((e) => aviso(e.message, true));
  }, 120);
});
$("#deslizador-tilt").addEventListener("input", (ev) => {
  $("#valor-tilt").textContent = ev.target.value;
  clearTimeout(temporizadorTilt);
  temporizadorTilt = setTimeout(() => {
    POST("/api/torreta", {
      pan: Number($("#deslizador-pan").value), tilt: Number(ev.target.value),
    }).catch((e) => aviso(e.message, true));
  }, 120);
});

/* ------------------------------------------------------- sondeo de estado */
function refrescarEstado(estado) {
  const { camara, torreta, vision, registro, seleccion } = estado;

  /* reloj y LEDs */
  $("#reloj").textContent = estado.hora;
  $("#medidor-fps").textContent = camara.fps || 0;
  const ledCam = $("#led-cam");
  ledCam.classList.toggle("encendido", camara.estado === "conectado");
  ledCam.classList.toggle("ambar", camara.estado === "reconectando");
  ledCam.classList.toggle("actividad", camara.estado === "reconectando");
  $("#estado-cam-texto").textContent =
    camara.estado === "conectado" ? "CONECTADA" : camara.estado.toUpperCase();
  $("#aviso-sin-senal").classList.toggle("oculto", camara.estado === "conectado");

  $("#led-ser").classList.toggle("encendido", torreta.conectada);
  $("#estado-torreta-texto").textContent = torreta.conectada
    ? `SERIE OK · ${torreta.puerto || ""}` : "DESCONECTADA";
  $("#lectura-pan").textContent = torreta.pan;
  $("#lectura-tilt").textContent = torreta.tilt;
  $("#lectura-puerto").textContent = torreta.puerto || "--";

  /* los deslizadores siguen a la torreta salvo que se estén moviendo */
  if (document.activeElement !== $("#deslizador-pan")) {
    $("#deslizador-pan").value = torreta.pan;
    $("#valor-pan").textContent = torreta.pan;
  }
  if (document.activeElement !== $("#deslizador-tilt")) {
    $("#deslizador-tilt").value = torreta.tilt;
    $("#valor-tilt").textContent = torreta.tilt;
  }

  /* modo e interruptor */
  modoActual = torreta.modo;
  $("#modo-manual").setAttribute("aria-pressed", torreta.modo === "manual");
  $("#modo-auto").setAttribute("aria-pressed", torreta.modo === "auto");
  document.querySelector(".interruptor-modo")
    .classList.toggle("activo-auto", torreta.modo === "auto");

  const enSeguimiento = torreta.modo === "auto";
  $("#led-trk").classList.toggle("encendido", enSeguimiento && Boolean(seleccion));
  $("#led-trk").classList.toggle("cian", enSeguimiento && Boolean(seleccion));

  /* selección: mantener el estado local sincronizado */
  if (seleccion !== seleccionActual) {
    seleccionActual = seleccion;
    refrescarRostros();
  }

  /* registro en curso */
  if (registro.activo || registroActivoLocal) {
    registroActivoLocal = registro.activo;
    $("#registro-overlay").classList.toggle("oculto", !registro.activo);
    if (registro.activo) {
      $("#registro-progreso").textContent = `${registro.capturas}/${registro.objetivo}`;
      $("#registro-fase").textContent = registro.fase || "…";
      $("#registro-relleno").style.width =
        `${(100 * registro.capturas / registro.objetivo).toFixed(1)}%`;
      document.querySelector(".registro-barra")
        .setAttribute("aria-valuenow", registro.capturas);
    } else if (registro.fase === "completado" || registro.fase === "cancelado") {
      $("#registro-overlay").classList.add("oculto");
      refrescarRostros();
    }
  }

  /* medidores */
  $("#m-fps").textContent = camara.fps || 0;
  $("#m-det").textContent = `${vision.latencia_det_ms} ms`;
  $("#m-rec").textContent = `${vision.latencia_rec_ms} ms`;
  $("#m-caras").textContent = vision.caras;
  $("#m-modo").textContent = torreta.modo ? torreta.modo.toUpperCase() : "--";
  $("#m-objetivo").textContent = seleccion || "NINGUNO";
}

function bucle() {
  Promise.all([api("/api/estado"), api(`/api/eventos?desde=${ultimoEvento}`)])
    .then(([estado, eventos]) => {
      refrescarEstado(estado);
      for (const e of eventos) { lineaTerminal(e); ultimoEvento = e.id; }
    })
    .catch(() => { /* el servidor puede reiniciarse: reintentar */ });
}

/* --------------------------------------------------------------- arranque */
refrescarRostros();
setInterval(bucle, 700);
bucle();
$("#led-pwr").classList.add("encendido");