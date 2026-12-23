import { chiedi, mandaInBlocco, mandaModulo, numeroAParole } from "./comune.js";

const ULTIMA = "sistemare.ultima";
const pagina = document.getElementById("pagina-sistemare");
const striscia = pagina.querySelector("[data-detto-pagina]");
const testo = striscia.querySelector("[data-testo]");
const tastoAnnulla = striscia.querySelector("[data-annulla-ultima]");
const finestra = document.getElementById("ds-elenco");
const dentro = finestra.querySelector("[data-dentro]");

let annullabile = null;

function di(cosa) {
    testo.textContent = cosa;
    striscia.hidden = false;
}

function ricarica(detto, annulla = null) {
    try { sessionStorage.setItem(ULTIMA, JSON.stringify({ detto, annulla, quando: Date.now() })); } catch { }
    location.reload();
}

function mostraUltima() {
    let ultima = null;
    try {
        ultima = JSON.parse(sessionStorage.getItem(ULTIMA) || "null");
        sessionStorage.removeItem(ULTIMA);
    } catch { }
    if (!ultima || Date.now() - ultima.quando > 60000) return;
    di(ultima.detto);
    annullabile = ultima.annulla;
    tastoAnnulla.hidden = !annullabile;
}

async function prova(tasti, cosa, seNo = di) {
    tasti.forEach((tasto) => { tasto.disabled = true; });
    try {
        await cosa();
    } catch (errore) {
        tasti.forEach((tasto) => { tasto.disabled = false; });
        seNo(errore.message);
    }
}

tastoAnnulla.addEventListener("click", () => prova([tastoAnnulla], async () => {
    if (annullabile.firma) await mandaModulo("/api/doppioni/rimetti", { firma: annullabile.firma });
    else await mandaInBlocco({ azione: annullabile.azione, scatti: annullabile.scatti });
    ricarica("Annullato: è tutto come prima.");
}));

const deiVicini = (tasto) => [...tasto.closest("[data-riquadro]").querySelectorAll("button")];

function rispondiAlGruppo(tasto) {
    const { firma, tieni } = tasto.dataset;
    prova(deiVicini(tasto), async () => {
        if (tieni) await mandaModulo("/api/doppioni/tieni", { firma, file_id: tieni });
        else await mandaModulo("/api/doppioni/diverse", { firma });
        ricarica(tieni ? "Fatto. Quello che non hai tenuto è fuori dalla Galleria, il file è ancora sul disco."
            : "Va bene, restano tutte in Galleria.", { firma });
    });
}

function rispondi(tasto) {
    const { rispondi: azione, caso, detto, annulla } = tasto.dataset;
    prova(deiVicini(tasto), async () => {
        const scatti = caso ? (await chiedi(`/api/sistemare/scatti/${caso}`)).scatti
            : tasto.dataset.scatti.split(",").map(Number);
        await mandaInBlocco({ azione, scatti });
        ricarica(detto, annulla ? { azione: annulla, scatti } : null);
    });
}

const FATTO = {
    data: "Fatto, ho scritto la data.",
    data_giusta: "Va bene, tengo quelle date.",
    lascia_senza_data: "Restano senza data. Le ritrovi in fondo, in «Controlli da fare a mano».",
    non_schermata: "Va bene, sono foto.",
    fuori_archivio: "Fuori dalla Galleria. I file sono ancora sul disco.",
};

let scelti = new Set();
let casoAperto = "";

const voci = () => [...dentro.querySelectorAll("[data-scatto]")];
const azioni = () => [...dentro.querySelectorAll("[data-azione]")];

function aggiorna() {
    const quanti = scelti.size;
    const giorno = dentro.querySelector("[data-giorno]");
    voci().forEach((voce) => voce.setAttribute("aria-pressed", String(scelti.has(Number(voce.dataset.scatto)))));
    const scritta = dentro.querySelector("[data-scelti]");
    if (!scritta) return;
    scritta.textContent = quanti === 0 ? "Tocca le foto per sceglierle"
        : quanti === 1 ? "1 scelta" : `${numeroAParole(quanti)} scelte`;
    dentro.querySelector("[data-tutte]").textContent = quanti ? "Togli la scelta" : "Scegli tutte";
    azioni().forEach((tasto) => {
        tasto.disabled = !quanti || (tasto.dataset.azione === "data" && !giorno.value);
    });
}

async function unPezzo(da) {
    const risposta = await fetch(`/sistemare/elenco/${casoAperto}?da=${da}`);
    if (!risposta.ok) throw new Error("L'elenco non si è aperto. Riprova.");
    return risposta.text();
}

async function apriElenco(tasto) {
    casoAperto = tasto.dataset.elenco;
    scelti = new Set();
    finestra.querySelector("h2").textContent = tasto.closest("[data-riquadro]").querySelector("h2").textContent;
    dentro.replaceChildren();
    finestra.showModal();
    try {
        dentro.innerHTML = await unPezzo(0);
    } catch (errore) {
        dentro.textContent = errore.message;
        return;
    }
    if ("giaScelte" in tasto.dataset) scelti = new Set(voci().map((voce) => Number(voce.dataset.scatto)));
    aggiorna();
    dentro.querySelector("[data-giorno]")?.focus();
}

async function mostraAltri(tasto) {
    await prova([tasto], async () => {
        const nuovo = document.createElement("template");
        nuovo.innerHTML = await unPezzo(tasto.dataset.altre);
        dentro.querySelector("[data-pezzo]").append(...nuovo.content.querySelector("[data-pezzo]").children);
        const altro = nuovo.content.querySelector("[data-altre]");
        if (altro) tasto.replaceWith(altro);
        else tasto.remove();
        aggiorna();
    });
}

dentro.addEventListener("input", aggiorna);
dentro.addEventListener("click", (evento) => {
    const voce = evento.target.closest("[data-scatto]");
    if (voce) {
        const numero = Number(voce.dataset.scatto);
        if (!scelti.delete(numero)) scelti.add(numero);
        aggiorna();
        return;
    }
    const altre = evento.target.closest("[data-altre]");
    if (altre) {
        mostraAltri(altre);
        return;
    }
    const guasto = dentro.querySelector("[data-guasto]");
    const dillo = (cosa) => { guasto.textContent = cosa; guasto.hidden = false; };
    const tutte = evento.target.closest("[data-tutte]");
    if (tutte) {
        if (scelti.size) {
            scelti.clear();
            aggiorna();
            return;
        }
        prova([tutte], async () => {
            scelti = new Set((await chiedi(`/api/sistemare/scatti/${casoAperto}`)).scatti);
            tutte.disabled = false;
            aggiorna();
        }, dillo);
        return;
    }
    const tasto = evento.target.closest("[data-azione]");
    if (!tasto) return;
    const azione = tasto.dataset.azione;
    const scatti = [...scelti];
    const giorno = dentro.querySelector("[data-giorno]")?.value || "";
    prova(azioni(), async () => {
        await mandaInBlocco({ azione, scatti, giorno });
        ricarica(FATTO[azione], azione === "fuori_archivio" ? { azione: "rimetti_in_archivio", scatti } : null);
    }, dillo);
});

pagina.addEventListener("click", (evento) => {
    const tasto = evento.target.closest("button");
    if (!tasto) return;
    if (tasto.dataset.elenco) apriElenco(tasto);
    else if (tasto.dataset.firma) rispondiAlGruppo(tasto);
    else if (tasto.dataset.rispondi) rispondi(tasto);
});

pagina.querySelectorAll(".ds-foto img").forEach((foto) => {
    const senza = () => foto.closest("figure").classList.add("ds-senza-foto");
    foto.addEventListener("error", senza);
    if (foto.complete && !foto.naturalWidth) senza();
});

if (location.hash === "#controlli") document.getElementById("controlli").open = true;

const cerca = pagina.querySelector("[data-cerca-doppioni] .barretta > span");
if (cerca) {
    const orologio = setInterval(async () => {
        if (document.hidden) return;
        let dati;
        try { dati = await chiedi("/api/doppioni"); } catch { return; }
        if (dati.percento != null) cerca.style.width = `${dati.percento}%`;
        if (!dati.sta_lavorando) { clearInterval(orologio); location.reload(); }
    }, 1500);
}

mostraUltima();
