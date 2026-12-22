const SOLO_MODIFICATORI = new Set(["Control", "Alt", "Shift", "Meta", "AltGraph", "CapsLock", "NumLock", "ScrollLock", "OS", "Dead", "Unidentified", "Process"]);
const MOUSE = { 3: "Mouse4", 4: "Mouse5" };
const FRECCIA = { Mouse4: "ArrowLeft", Mouse5: "ArrowRight" };
const premutiCome = {};
const NOMI = {
    Space: "Spazio", Enter: "Invio", Escape: "Esc", Delete: "Canc", Backspace: "Cancella indietro",
    Tab: "Tab", Home: "Inizio", End: "Fine", PageUp: "Pagina su", PageDown: "Pagina giù",
    ArrowLeft: "←", ArrowRight: "→", ArrowUp: "↑", ArrowDown: "↓", Ctrl: "Ctrl", Alt: "Alt", Shift: "Maiusc",
    Mouse4: "Mouse indietro", Mouse5: "Mouse avanti",
};

let scelti = {};
try {
    const scritto = document.getElementById("dati-tasti");
    scelti = scritto ? JSON.parse(scritto.textContent) || {} : {};
} catch (errore) {
    scelti = {};
}

export function combinazione(evento) {
    let tasto = evento.key;
    if (!tasto || SOLO_MODIFICATORI.has(tasto)) return "";
    if (tasto === " " || tasto === "Spacebar") tasto = "Space";
    const altgr = typeof evento.getModifierState === "function" && evento.getModifierState("AltGraph");
    const mod = [];
    if (!altgr && (evento.ctrlKey || evento.metaKey)) mod.push("Ctrl");
    if (!altgr && evento.altKey) mod.push("Alt");
    let maiusc = evento.shiftKey;
    if (tasto.length === 1) {
        if (/\p{L}/u.test(tasto)) tasto = tasto.toUpperCase();
        else maiusc = false;
    }
    if (maiusc) mod.push("Shift");
    return [...mod, tasto].join("+");
}

export function tastiDi(id) {
    return scelti[id] || [];
}

export function e(evento, id) {
    const qui = combinazione(evento);
    return !!qui && tastiDi(id).includes(qui);
}

export function quale(evento, ids) {
    const qui = combinazione(evento);
    if (!qui) return null;
    return ids.find((id) => tastiDi(id).includes(qui)) || null;
}

function pezzi(combo) {
    if (combo === "+") return ["+"];
    if (combo.endsWith("++")) return [...combo.slice(0, -2).split("+"), "+"];
    return combo.split("+");
}

export function aParole(combo) {
    return pezzi(combo).filter(Boolean).map((p) => NOMI[p] || p).join(" + ");
}

export function nomeDi(id) {
    const tutti = tastiDi(id);
    return tutti.length ? aParole(tutti[0]) : "";
}

const zoneAttive = new Set();

export function usaZona(nome) {
    zoneAttive.add(nome);
}

export function usatoQui(evento) {
    const qui = combinazione(evento);
    if (!qui) return false;
    return Object.entries(scelti).some(([id, tasti]) => {
        const zona = id.split(".", 1)[0];
        return zona !== "ovunque" && zoneAttive.has(zona) && tasti.includes(qui);
    });
}

export function aggiorna(nuovi) {
    scelti = nuovi || {};
    document.dispatchEvent(new CustomEvent("tasti-cambiati"));
}

export function riempi(dove = document) {
    dove.querySelectorAll("[data-tasto-di]").forEach((segno) => {
        const nome = nomeDi(segno.dataset.tastoDi);
        segno.textContent = nome;
        segno.hidden = !nome;
    });
    dove.querySelectorAll("[data-tasto-titolo]").forEach((chi) => {
        if (chi.dataset.titoloSenzaTasto === undefined) {
            chi.dataset.titoloSenzaTasto = (chi.getAttribute("title") || "").replace(/ \([^()]*\)$/, "");
        }
        const nome = nomeDi(chi.dataset.tastoTitolo);
        chi.setAttribute("title", chi.dataset.titoloSenzaTasto + (nome ? ` (${nome})` : ""));
    });
}

function mandaIlMouse(evento) {
    const nome = MOUSE[evento.button];
    if (!nome) return;
    evento.preventDefault();
    if (evento.type === "auxclick") return;
    const dove = document.activeElement && document.activeElement !== document.documentElement
        ? document.activeElement : document.body;
    const manda = (tipo, tasto) => dove.dispatchEvent(new KeyboardEvent(tipo, {
        key: tasto, code: tasto, bubbles: true, cancelable: true, composed: true,
        ctrlKey: evento.ctrlKey, altKey: evento.altKey, shiftKey: evento.shiftKey, metaKey: evento.metaKey,
    }));
    if (evento.type === "mouseup") {
        manda("keyup", premutiCome[nome] || nome);
        delete premutiCome[nome];
        return;
    }
    const libero = manda("keydown", nome) && !usatoQui(new KeyboardEvent("keydown", {
        key: nome, ctrlKey: evento.ctrlKey, altKey: evento.altKey, shiftKey: evento.shiftKey, metaKey: evento.metaKey,
    }));
    premutiCome[nome] = libero ? FRECCIA[nome] : nome;
    if (libero) manda("keydown", FRECCIA[nome]);
}

if (!window.__tastiDelMouse) {
    window.__tastiDelMouse = true;
    ["mousedown", "mouseup", "auxclick"].forEach((tipo) => window.addEventListener(tipo, mandaIlMouse, true));
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => riempi());
else riempi();
document.addEventListener("tasti-cambiati", () => riempi());
