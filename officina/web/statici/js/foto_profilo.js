import { chiedi, manda } from "./comune.js";

const finestra = document.getElementById("fp-finestra");

const $ = (s, r = finestra) => r.querySelector(s);
const $$ = (s, r = finestra) => [...r.querySelectorAll(s)];

const MINIMO_IN_PUNTI = 48;
const PASSO_ROTELLA = 0.0015;
const PASSO_TASTI = 0.04;
const ZOOM_TASTI = 1.12;

const stato = {
    persona: finestra ? Number(finestra.dataset.persona) : 0,
    dati: null,
    scelta: null,
    cx: 0.5,
    cy: 0.5,
    lato: 1,
    pronta: false,
    salvo: false,
    puntatori: new Map(),
    pizzico: null,
};

const indirizzo = (coda = "") => `/api/persone/${stato.persona}/profilo${coda}`;

function mostraErrore(dove, messaggio) {
    const riga = document.getElementById(dove);
    if (!riga) return;
    riga.textContent = messaggio || "";
    riga.hidden = !messaggio;
}

function pulisciErrori() {
    mostraErrore("fp-errore-scegli", "");
    mostraErrore("fp-errore-editor", "");
}

function vaiA(parte) {
    $("#fp-scegli").hidden = parte !== "scegli";
    $("#fp-editor").hidden = parte !== "editor";
    if (parte === "editor") requestAnimationFrame(() => { disegna(); $("#fp-cornice").focus({ preventScroll: true }); });
}

function apriLinguetta(quale) {
    $$("[data-fp-linguetta]").forEach((tasto) => {
        const sua = tasto.dataset.fpLinguetta === quale;
        tasto.setAttribute("aria-selected", sua ? "true" : "false");
        tasto.tabIndex = sua ? 0 : -1;
        document.getElementById(tasto.dataset.fpLinguetta).hidden = !sua;
    });
}

function tessera(classe, sorgente, etichetta, quando) {
    const tasto = document.createElement("button");
    tasto.type = "button";
    tasto.className = classe;
    tasto.setAttribute("aria-label", etichetta);
    const foto = document.createElement("img");
    foto.src = sorgente;
    foto.alt = "";
    foto.loading = "lazy";
    foto.decoding = "async";
    foto.draggable = false;
    tasto.append(foto);
    tasto.addEventListener("click", quando);
    return tasto;
}

function riempiGriglie() {
    const volti = $('[data-fp-griglia="volti"]');
    const scatti = $('[data-fp-griglia="scatti"]');
    volti.replaceChildren();
    scatti.replaceChildren();
    const { dati } = stato;
    if (!dati.volti.length) {
        const vuoto = document.createElement("p");
        vuoto.className = "minuscolo tenue";
        vuoto.textContent = "Non ci sono volti da usare: prova con una foto dal computer.";
        volti.append(vuoto);
        scatti.append(vuoto.cloneNode(true));
    }
    dati.volti.forEach((volto, posto) => {
        volti.append(tessera("fp-tessera fp-tessera-volto", `/volto/${volto.id}?lato=160`,
            posto === 0 ? "Il volto più nitido" : `Volto ${posto + 1}`,
            () => daUnVolto(volto, dati.attorno_al_volto)));
    });
    dati.scatti.forEach((scatto, posto) => {
        scatti.append(tessera("fp-tessera fp-tessera-scatto", `/miniatura/${scatto.file_id}`,
            `Scatto ${posto + 1}`, () => daUnVolto(scatto, dati.attorno_nello_scatto)));
    });
}

function aggiornaTasti() {
    const scelta = stato.dati && stato.dati.scelta;
    $("[data-fp-aggiusta]").hidden = !scelta;
    $("[data-fp-automatica]").hidden = !scelta;
}

async function apri(linguetta = "fp-volti") {
    if (!finestra) return;
    pulisciErrori();
    apriLinguetta(linguetta);
    vaiA("scegli");
    if (!finestra.open) finestra.showModal();
    try {
        stato.dati = await chiedi(indirizzo());
    } catch (errore) {
        mostraErrore("fp-errore-scegli", errore.message);
        return;
    }
    riempiGriglie();
    aggiornaTasti();
}

function attorno(riquadro, larghezza, altezza, quanto) {
    const [x, y, larga, alta] = riquadro.map(Number);
    const corto = Math.min(larghezza, altezza);
    const lato = Math.max(larga * larghezza, alta * altezza) * quanto / corto;
    return { cx: x + larga / 2, cy: y + alta / 2, lato: Math.min(lato, 1) };
}

function caricaNellEditor(sorgente, scelta, primoRitaglio) {
    const foto = $("#fp-immagine");
    stato.scelta = scelta;
    stato.pronta = false;
    $("#fp-carica").hidden = false;
    $("[data-fp-salva]").disabled = true;
    pulisciErrori();
    vaiA("editor");
    foto.onload = () => {
        const ritaglio = primoRitaglio(foto.naturalWidth, foto.naturalHeight);
        stato.cx = ritaglio.cx;
        stato.cy = ritaglio.cy;
        stato.lato = ritaglio.lato;
        stato.pronta = true;
        $("#fp-carica").hidden = true;
        $("[data-fp-salva]").disabled = false;
        trattieni();
        disegna();
    };
    foto.onerror = () => {
        $("#fp-carica").hidden = true;
        mostraErrore("fp-errore-editor", "Questa foto non si è lasciata aprire.");
    };
    foto.src = sorgente;
}

function daUnVolto(volto, quanto) {
    caricaNellEditor(indirizzo(`/volto/${volto.id}`), { come: "volto", volto_id: volto.id },
        (larghezza, altezza) => attorno(volto.riquadro, larghezza, altezza, quanto));
}

function daImportata(sorgente, ritaglio) {
    caricaNellEditor(indirizzo(`/importata/${encodeURIComponent(sorgente)}`),
        { come: "importata", sorgente }, () => ritaglio || { cx: 0.5, cy: 0.5, lato: 1 });
}

function aggiusta() {
    const scelta = stato.dati && stato.dati.scelta;
    if (!scelta) return;
    if (scelta.come === "volto") {
        caricaNellEditor(indirizzo(`/volto/${scelta.volto_id}`),
            { come: "volto", volto_id: scelta.volto_id }, () => ({ ...scelta.ritaglio }));
    } else {
        daImportata(scelta.sorgente, { ...scelta.ritaglio });
    }
}

async function importa(file) {
    if (!file) return;
    pulisciErrori();
    const etichetta = $(".fp-scegli-file");
    etichetta.classList.add("fp-occupato");
    try {
        const fatto = await chiedi(indirizzo("/importa"), {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: file,
        });
        daImportata(fatto.sorgente, null);
    } catch (errore) {
        mostraErrore("fp-errore-scegli", errore.message);
    } finally {
        etichetta.classList.remove("fp-occupato");
        $("#fp-file").value = "";
    }
}

function misure() {
    const foto = $("#fp-immagine");
    const larghezza = foto.naturalWidth || 1;
    const altezza = foto.naturalHeight || 1;
    const corto = Math.min(larghezza, altezza);
    return { larghezza, altezza, corto, minimo: Math.min(1, MINIMO_IN_PUNTI / corto) };
}

function trattieni() {
    const { larghezza, altezza, corto, minimo } = misure();
    stato.lato = Math.min(Math.max(stato.lato, minimo), 1);
    const mezzoX = (stato.lato * corto) / (2 * larghezza);
    const mezzoY = (stato.lato * corto) / (2 * altezza);
    stato.cx = Math.min(Math.max(stato.cx, mezzoX), 1 - mezzoX);
    stato.cy = Math.min(Math.max(stato.cy, mezzoY), 1 - mezzoY);
}

function quadroDellaCornice() {
    return $("#fp-cornice").getBoundingClientRect().width || 1;
}

function scala() {
    return quadroDellaCornice() / (stato.lato * misure().corto);
}

function disegna() {
    if (!stato.pronta) return;
    const foto = $("#fp-immagine");
    const { larghezza, altezza, corto, minimo } = misure();
    const quadro = quadroDellaCornice();
    const s = scala();
    const x = quadro / 2 - stato.cx * larghezza * s;
    const y = quadro / 2 - stato.cy * altezza * s;
    foto.style.width = `${larghezza}px`;
    foto.style.height = `${altezza}px`;
    foto.style.transform = `translate(${x}px, ${y}px) scale(${s})`;
    const barra = $("#fp-zoom");
    const lontano = Math.log(1 / minimo);
    barra.value = lontano > 0 ? String(Math.round((Math.log(1 / stato.lato) / lontano) * 1000)) : "0";
    barra.disabled = lontano <= 0;
    const lato = stato.lato * corto;
    const sinistra = stato.cx * larghezza - lato / 2;
    const alto = stato.cy * altezza - lato / 2;
    $$("[data-fp-anteprima]").forEach((tela) => {
        const misura = tela.clientWidth || 1;
        const punti = Math.max(1, Math.round(misura * (window.devicePixelRatio || 1)));
        if (tela.width !== punti) {
            tela.width = punti;
            tela.height = punti;
        }
        const pennello = tela.getContext("2d");
        pennello.clearRect(0, 0, punti, punti);
        pennello.save();
        pennello.beginPath();
        pennello.arc(punti / 2, punti / 2, punti / 2, 0, Math.PI * 2);
        pennello.clip();
        pennello.imageSmoothingEnabled = true;
        pennello.imageSmoothingQuality = "high";
        pennello.drawImage(foto, sinistra, alto, lato, lato, 0, 0, punti, punti);
        pennello.restore();
    });
}

function ingrandisciIntorno(nuovoLato, mx, my) {
    const { larghezza, altezza } = misure();
    const quadro = quadroDellaCornice();
    const prima = scala();
    const px = stato.cx * larghezza + (mx - quadro / 2) / prima;
    const py = stato.cy * altezza + (my - quadro / 2) / prima;
    stato.lato = nuovoLato;
    trattieni();
    const dopo = scala();
    stato.cx = (px - (mx - quadro / 2) / dopo) / larghezza;
    stato.cy = (py - (my - quadro / 2) / dopo) / altezza;
    trattieni();
    disegna();
}

function sposta(dx, dy) {
    const { larghezza, altezza } = misure();
    const s = scala();
    stato.cx -= dx / (larghezza * s);
    stato.cy -= dy / (altezza * s);
    trattieni();
    disegna();
}

function dentroLaCornice(evento) {
    const quadro = $("#fp-cornice").getBoundingClientRect();
    return [evento.clientX - quadro.left, evento.clientY - quadro.top];
}

function preparaLaCornice() {
    const cornice = $("#fp-cornice");
    cornice.addEventListener("pointerdown", (evento) => {
        if (!stato.pronta || evento.button > 0) return;
        cornice.setPointerCapture(evento.pointerId);
        stato.puntatori.set(evento.pointerId, dentroLaCornice(evento));
        cornice.classList.add("fp-trascina");
        if (stato.puntatori.size === 2) {
            const [a, b] = [...stato.puntatori.values()];
            stato.pizzico = { distanza: Math.hypot(a[0] - b[0], a[1] - b[1]), lato: stato.lato };
        }
    });
    cornice.addEventListener("pointermove", (evento) => {
        const prima = stato.puntatori.get(evento.pointerId);
        if (!prima) return;
        const ora = dentroLaCornice(evento);
        stato.puntatori.set(evento.pointerId, ora);
        if (stato.puntatori.size === 1) {
            sposta(ora[0] - prima[0], ora[1] - prima[1]);
        } else if (stato.puntatori.size === 2 && stato.pizzico) {
            const [a, b] = [...stato.puntatori.values()];
            const distanza = Math.hypot(a[0] - b[0], a[1] - b[1]);
            if (distanza > 0 && stato.pizzico.distanza > 0) {
                sposta((ora[0] - prima[0]) / 2, (ora[1] - prima[1]) / 2);
                ingrandisciIntorno(stato.pizzico.lato * (stato.pizzico.distanza / distanza),
                    (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
            }
        }
    });
    const lascia = (evento) => {
        stato.puntatori.delete(evento.pointerId);
        if (stato.puntatori.size < 2) stato.pizzico = null;
        if (!stato.puntatori.size) cornice.classList.remove("fp-trascina");
    };
    cornice.addEventListener("pointerup", lascia);
    cornice.addEventListener("pointercancel", lascia);
    cornice.addEventListener("wheel", (evento) => {
        if (!stato.pronta) return;
        evento.preventDefault();
        const passi = evento.deltaMode === 1 ? evento.deltaY * 16 : evento.deltaMode === 2 ? evento.deltaY * 400 : evento.deltaY;
        const forza = evento.ctrlKey ? PASSO_ROTELLA * 4 : PASSO_ROTELLA;
        const [mx, my] = dentroLaCornice(evento);
        ingrandisciIntorno(stato.lato * Math.exp(passi * forza), mx, my);
    }, { passive: false });
    cornice.addEventListener("keydown", (evento) => {
        if (!stato.pronta) return;
        const quadro = quadroDellaCornice();
        const passo = quadro * PASSO_TASTI * (evento.shiftKey ? 4 : 1);
        const mosse = { ArrowLeft: [passo, 0], ArrowRight: [-passo, 0], ArrowUp: [0, passo], ArrowDown: [0, -passo] };
        if (mosse[evento.key]) {
            evento.preventDefault();
            sposta(...mosse[evento.key]);
        } else if (evento.key === "+" || evento.key === "=") {
            evento.preventDefault();
            ingrandisciIntorno(stato.lato / ZOOM_TASTI, quadro / 2, quadro / 2);
        } else if (evento.key === "-" || evento.key === "_") {
            evento.preventDefault();
            ingrandisciIntorno(stato.lato * ZOOM_TASTI, quadro / 2, quadro / 2);
        }
    });
    $("#fp-zoom").addEventListener("input", (evento) => {
        if (!stato.pronta) return;
        const { minimo } = misure();
        const quanto = Number(evento.target.value) / 1000;
        const quadro = quadroDellaCornice();
        ingrandisciIntorno(Math.exp(-quanto * Math.log(1 / minimo)), quadro / 2, quadro / 2);
    });
    new ResizeObserver(() => disegna()).observe(cornice);
}

async function salva() {
    if (!stato.pronta || stato.salvo) return;
    stato.salvo = true;
    const tasto = $("[data-fp-salva]");
    tasto.disabled = true;
    pulisciErrori();
    try {
        await manda(indirizzo(), {
            ...stato.scelta,
            ritaglio: { cx: stato.cx, cy: stato.cy, lato: stato.lato },
        });
        finestra.close();
        window.location.reload();
    } catch (errore) {
        mostraErrore("fp-errore-editor", errore.message);
        tasto.disabled = false;
    } finally {
        stato.salvo = false;
    }
}

async function lasciaStare() {
    try {
        await manda(indirizzo("/annulla"));
    } catch (errore) {
        return;
    }
}

async function eRicarica(coda, dove) {
    try {
        await manda(indirizzo(coda));
        if (finestra.open) finestra.close();
        window.location.reload();
    } catch (errore) {
        mostraErrore(dove, errore.message);
    }
}

function avvia() {
    if (!finestra || !stato.persona) return;
    document.getElementById("fp-apri")?.addEventListener("click", () => apri());
    document.querySelector("[data-fp-scegli]")?.addEventListener("click", () => apri());
    document.querySelector("[data-fp-va-bene]")?.addEventListener("click", (evento) => {
        evento.currentTarget.disabled = true;
        eRicarica("/va-bene", "fp-errore-scegli");
    });
    $$("[data-fp-linguetta]").forEach((tasto) => {
        tasto.addEventListener("click", () => apriLinguetta(tasto.dataset.fpLinguetta));
        tasto.addEventListener("keydown", (evento) => {
            if (evento.key !== "ArrowRight" && evento.key !== "ArrowLeft") return;
            const tutte = $$("[data-fp-linguetta]");
            const qui = tutte.indexOf(tasto);
            const prossima = tutte[(qui + (evento.key === "ArrowRight" ? 1 : tutte.length - 1)) % tutte.length];
            apriLinguetta(prossima.dataset.fpLinguetta);
            prossima.focus();
        });
    });
    $("#fp-file").addEventListener("change", (evento) => importa(evento.target.files[0]));
    $("[data-fp-aggiusta]").addEventListener("click", aggiusta);
    $("[data-fp-automatica]").addEventListener("click", () => eRicarica("/automatica", "fp-errore-scegli"));
    $("[data-fp-indietro]").addEventListener("click", () => { pulisciErrori(); vaiA("scegli"); });
    $("[data-fp-salva]").addEventListener("click", salva);
    $$("[data-fp-annulla]").forEach((tasto) => tasto.addEventListener("click", () => finestra.close()));
    finestra.addEventListener("close", () => {
        stato.pronta = false;
        $("#fp-immagine").removeAttribute("src");
        lasciaStare();
    });
    preparaLaCornice();
}

avvia();
