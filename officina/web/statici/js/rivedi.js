import { aspettaLArchivio, chiedi, leggiDatiIncorporati, manda, numeroAParole,
    siStaScrivendo } from "./comune.js";
import { confronta, suUnCursore } from "./confronto.js";
import { quale, riempi, usaZona } from "./tasti.js";

usaZona("rivedi");

const QUANTE_PRIMA = 1;
const QUANTE_DOPO = 2;

let dati = leggiDatiIncorporati("dati-rivedi") || { scelta: null, saltate: [] };
let scelta = dati.scelta;
let confronto = null;
let staDecidendo = false;
let staAndando = false;
let ordine = scelta ? [scelta.id] : [];
let scelte = new Map(scelta && scelta.in_sospeso ? [[scelta.id, scelta.in_sospeso]] : []);
let bloccate = new Set(scelta && scelta.bloccata ? [scelta.id] : []);
let finito = false;
let seguoLApplicazione = false;
let ultimaApplicazione = null;
const pronte = new Map();
const FATTA = { approva: "Approvata", rifiuta: "Rifiutata" };

function di(testo, forte) {
    const esito = document.getElementById("esito-rivedi");
    if (!esito) return;
    esito.textContent = testo || "";
    esito.classList.toggle("forte", Boolean(forte));
    if (forte) esito.setAttribute("role", "alert");
    else esito.removeAttribute("role");
}

function indirizzo(id) {
    return `/miglioramento/rivedi?quale=${encodeURIComponent(id)}`;
}

async function inMemoria(url) {
    const risposta = await fetch(url, { credentials: "same-origin" });
    if (!risposta.ok) throw new Error(`immagine ${risposta.status}`);
    return URL.createObjectURL(await risposta.blob());
}

function lascia(id) {
    const lavoro = pronte.get(id);
    pronte.delete(id);
    if (!lavoro) return;
    lavoro.then((pronta) => {
        if (pronta.immagini) Object.values(pronta.immagini).forEach((url) => URL.revokeObjectURL(url));
    }, () => {});
}

function prepara(id) {
    if (pronte.has(id)) return pronte.get(id);
    const lavoro = (async () => {
        const risposta = await fetch(indirizzo(id), { credentials: "same-origin" });
        if (!risposta.ok) throw new Error(`pagina ${risposta.status}`);
        const documento = new DOMParser().parseFromString(await risposta.text(), "text/html");
        const pagina = documento.querySelector(".pagina-rivedi");
        let suoi = null;
        try { suoi = JSON.parse(documento.getElementById("dati-rivedi")?.textContent || "null"); } catch (errore) {  }
        const sua = suoi && suoi.scelta;
        if (!pagina || !sua || sua.id !== id) throw new Error("non c'è più");
        let immagini = null;
        const prima = pagina.querySelector(".rivedi-lato[data-lato='prima'] img");
        const dopo = pagina.querySelector(".rivedi-lato[data-lato='dopo'] img");
        if (prima && dopo) {
            const [unaPrima, unaDopo] = await Promise.all([inMemoria(prima.getAttribute("src")),
                inMemoria(dopo.getAttribute("src"))]);
            immagini = { prima: unaPrima, dopo: unaDopo };
            prima.setAttribute("src", unaPrima);
            dopo.setAttribute("src", unaDopo);
            await Promise.all([unaPrima, unaDopo].map((url) => {
                const prova = new Image();
                prova.src = url;
                return prova.decode().catch(() => {});
            }));
        }
        return { pagina, dati: suoi, immagini };
    })();
    pronte.set(id, lavoro);
    lavoro.catch(() => { if (pronte.get(id) === lavoro) pronte.delete(id); });
    return lavoro;
}

function prossimaDaDecidere(id) {
    const i = ordine.indexOf(id);
    for (let passo = 1; passo <= ordine.length; passo += 1) {
        const altra = ordine[(Math.max(i, 0) + passo) % ordine.length];
        if (altra !== id && !scelte.has(altra)) return altra;
    }
    return null;
}

function vicini(id) {
    const i = ordine.indexOf(id);
    if (i < 0 || ordine.length < 2) return [];
    const fuori = [];
    const prossima = prossimaDaDecidere(id);
    if (prossima !== null) fuori.push(prossima);
    for (let passo = 1; passo <= QUANTE_DOPO; passo += 1) fuori.push(ordine[(i + passo) % ordine.length]);
    for (let passo = 1; passo <= QUANTE_PRIMA; passo += 1) fuori.push(ordine[(i - passo + ordine.length) % ordine.length]);
    return [...new Set(fuori)].filter((altro) => altro !== id);
}

function preparaIVicini() {
    if (!scelta) return;
    const tenere = new Set([scelta.id, ...vicini(scelta.id)]);
    [...pronte.keys()].forEach((id) => { if (!tenere.has(id)) lascia(id); });
    vicini(scelta.id).forEach((id) => { prepara(id).catch(() => {}); });
}

async function aggiornaLOrdine() {
    try {
        const risposta = await chiedi("/api/miglioramento/rivedi/ordine");
        ordine = (risposta.ordine || []).map(Number);
        scelte = new Map(Object.entries(risposta.scelte || {}).map(([id, come]) => [Number(id), come]));
        mostraLApplicazione(risposta.applico);
    } catch (errore) {  }
    scriviDove();
}

function restanoAParole(quante) {
    if (quante === 0) return "· nessuna da decidere";
    if (quante === 1) return "· ne resta 1 da decidere";
    return `· ne restano ${numeroAParole(quante)} da decidere`;
}

function scriviDove() {
    if (!scelta) return;
    const i = ordine.indexOf(scelta.id);
    const quanti = document.querySelector("[data-rv-dove]");
    if (quanti && i >= 0) quanti.textContent = `${numeroAParole(i + 1)} di ${numeroAParole(ordine.length)}`;
    const restano = document.querySelector("[data-restano]");
    if (restano && i >= 0) restano.textContent = restanoAParole(ordine.filter((id) => !scelte.has(id)).length);
    const piuDiUna = ordine.length > 1;
    document.querySelectorAll("[data-decidi='dopo'], [data-decidi='prima']").forEach((tasto) => {
        tasto.hidden = !piuDiUna;
    });
    mostraLaScelta();
}

function mostraLaScelta() {
    if (!scelta) return;
    const mia = scelte.get(scelta.id) || null;
    const ferma = bloccate.has(scelta.id);
    const riquadro = document.getElementById("rv-scelta");
    if (riquadro) {
        riquadro.hidden = !mia;
        const fatta = riquadro.querySelector("[data-scelta-fatta]");
        if (fatta && mia) fatta.textContent = FATTA[mia];
        const come = riquadro.querySelector("[data-scelta-come]");
        if (come) {
            come.textContent = ferma ? "La sto applicando adesso: non si può più cambiare."
                : "Puoi cambiarla con Approva o Rifiuta, finché non premi «Ho finito» o esci da qui.";
        }
    }
    document.querySelectorAll("[data-decidi='approva'], [data-decidi='rifiuta']").forEach((tasto) => {
        tasto.setAttribute("aria-pressed", String(mia === tasto.dataset.decidi));
    });
    tastiAttivi(!staDecidendo);
}

function mostraLApplicazione(applico) {
    if (!applico) return;
    ultimaApplicazione = applico;
    bloccate = new Set((applico.bloccate || []).map(Number));
    const riquadro = document.getElementById("rv-applico");
    if (riquadro) {
        riquadro.hidden = !applico.sta_lavorando;
        const quante = riquadro.querySelector("[data-applico]");
        if (quante) quante.textContent = `${numeroAParole(applico.fatte || 0)} di ${numeroAParole(applico.totale || 0)}`;
    }
    if (applico.sta_lavorando && !seguoLApplicazione) {
        seguoLApplicazione = true;
        setTimeout(seguiLApplicazione, 1500);
    }
}

async function seguiLApplicazione() {
    let applico;
    try {
        applico = await chiedi("/api/miglioramento/rivedi/applica");
    } catch (errore) {
        seguoLApplicazione = false;
        return;
    }
    mostraLApplicazione(applico);
    mostraLaScelta();
    if (applico.sta_lavorando) {
        setTimeout(seguiLApplicazione, 1500);
        return;
    }
    seguoLApplicazione = false;
    await aggiornaLOrdine();
    if (scelta && !ordine.includes(scelta.id)) restaInRivedi("/miglioramento/rivedi");
}

async function vai(id, detto) {
    if (staAndando) return;
    staAndando = true;
    let pronta;
    try {
        pronta = await prepara(id);
    } catch (errore) {
        restaInRivedi(ordine.length ? indirizzo(id) : "/miglioramento/rivedi");
        return;
    }
    if (pronta.dati.scelta.archivio) {
        restaInRivedi(indirizzo(id));
        return;
    }
    if (confronto) confronto.suona(false);
    const nuova = document.importNode(pronta.pagina, true);
    document.querySelector(".pagina-rivedi").replaceWith(nuova);
    riempi(nuova);
    dati = pronta.dati;
    scelta = dati.scelta;
    history.replaceState(null, "", indirizzo(id));
    avvia();
    mostraLApplicazione(ultimaApplicazione);
    scriviDove();
    if (detto) di(detto.testo, detto.forte);
    staAndando = false;
    preparaIVicini();
}

function passa(verso) {
    if (!scelta || ordine.length < 2) return;
    const i = Math.max(0, ordine.indexOf(scelta.id));
    vai(ordine[(i + verso + ordine.length) % ordine.length]);
}

function tastiAttivi(si) {
    const ferma = Boolean(scelta) && bloccate.has(scelta.id);
    document.querySelectorAll("[data-decidi]").forEach((tasto) => {
        const come = tasto.dataset.decidi;
        const decide = come === "approva" || come === "rifiuta" || come === "annulla";
        tasto.disabled = !si || (decide && ferma) || (come === "approva" && !scelta.ci_sono);
        if (come === "annulla") tasto.hidden = ferma;
    });
}

function dimentica(ids) {
    ids.forEach((id) => lascia(id));
}

async function decidi(come) {
    if (!scelta || staDecidendo || staAndando) return;
    if (come === "dopo") { passa(1); return; }
    if (come === "prima") { passa(-1); return; }
    staDecidendo = true;
    tastiAttivi(false);
    const decisa = scelta.id;
    try {
        const risposta = await manda(`/api/miglioramento/${decisa}/${come}`, {});
        const insieme = (risposta.insieme || [decisa]).map(Number);
        insieme.forEach((id) => {
            if (risposta.scelta) scelte.set(id, risposta.scelta);
            else scelte.delete(id);
        });
        dimentica(insieme);
        staDecidendo = false;
        if (come === "annulla") {
            scriviDove();
            di(risposta.detto);
            return;
        }
        if (confronto) confronto.suona(false);
        if (window.movimenti?.decisoInRevisione) await window.movimenti.decisoInRevisione(come);
        const prossima = prossimaDaDecidere(decisa);
        if (prossima === null) {
            restaInRivedi("/miglioramento/rivedi");
            return;
        }
        await vai(prossima, { testo: risposta.detto, forte: false });
    } catch (errore) {
        staDecidendo = false;
        if (errore.codice === "sicuro_chiuso") {
            restaInRivedi();
            return;
        }
        di(errore.message, true);
        tastiAttivi(true);
    }
}

async function comeVannoLeCopie(id) {
    const avanzamento = document.getElementById("avanzamento-copie");
    const fatto = document.getElementById("fatto-copie");
    const righe = document.getElementById("righe-copie");
    const tasto = document.getElementById("fai-copie");
    if (!scelta || scelta.id !== id || !avanzamento) return;
    let stato;
    try {
        stato = await chiedi("/api/miglioramento/copie");
    } catch (errore) {
        return;
    }
    avanzamento.hidden = false;
    fatto.style.width = `${stato.sta_lavorando ? (stato.percento || 0) : 100}%`;
    righe.textContent = (stato.righe || []).slice(-1).join(" ");
    if (stato.guasto) {
        righe.textContent = stato.guasto;
        tasto.disabled = false;
        return;
    }
    if (stato.sta_lavorando) setTimeout(() => comeVannoLeCopie(id), 1000);
    else restaInRivedi(indirizzo(id));
}

function avvia() {
    confronto = confronta({ di });
    document.querySelectorAll("[data-decidi]").forEach((tasto) => {
        tasto.addEventListener("click", () => decidi(tasto.dataset.decidi));
    });
    const faiCopie = document.getElementById("fai-copie");
    if (faiCopie && scelta) {
        const id = scelta.id;
        faiCopie.addEventListener("click", async () => {
            faiCopie.disabled = true;
            try {
                await manda(`/api/miglioramento/${id}/copie`, {});
                comeVannoLeCopie(id);
            } catch (errore) {
                document.getElementById("righe-copie").textContent = errore.message;
                faiCopie.disabled = false;
            }
        });
        if (dati.copie && dati.copie.sta_lavorando) {
            faiCopie.disabled = true;
            comeVannoLeCopie(id);
        }
    }
    if (scelta && scelta.dall_archivio) guardaLArchivio();
}

let chiestoLArchivio = false;

async function seLArchivioSiEChiuso() {
    if (!scelta || !scelta.dall_archivio || chiestoLArchivio) return;
    chiestoLArchivio = true;
    try {
        const stato = await chiedi(`/api/dall-archivio/${scelta.file_id}`);
        if (stato.perche === "chiuso" || stato.perche === "si_apre") {
            restaInRivedi();
            return;
        }
    } catch (errore) {  }
    chiestoLArchivio = false;
}

function guardaLArchivio() {
    const rotto = (lato) => (lato.tagName === "VIDEO" ? lato.error !== null
        : lato.complete && !lato.naturalWidth);
    if ([...document.querySelectorAll("[data-prima]")].some(rotto)) seLArchivioSiEChiuso();
}

document.addEventListener("error", (evento) => {
    if (evento.target?.matches?.("[data-prima]")) seLArchivioSiEChiuso();
}, true);

const decise = dati.decise || null;

function restaInRivedi(dove) {
    finito = true;
    if (dove) window.location.href = dove;
    else window.location.reload();
}

window.addEventListener("pageshow", () => {
    finito = false;
    fetch("/api/miglioramento/rivedi/qui", { method: "POST" }).catch(() => {});
});

window.addEventListener("pagehide", () => {
    if (finito) return;
    try { navigator.sendBeacon("/api/miglioramento/rivedi/uscito"); } catch (errore) {  }
});

document.addEventListener("submit", (evento) => {
    if (evento.target?.matches?.("form[data-ho-finito]")) finito = true;
});

document.addEventListener("click", (evento) => {
    if (evento.target?.closest?.("a[data-indietro]")) finito = true;
});

document.addEventListener("keydown", (evento) => {
    if (siStaScrivendo(evento.target)) return;
    if (!scelta && decise) {
        if (quale(evento, ["rivedi.prima"]) === "rivedi.prima") {
            evento.preventDefault();
            restaInRivedi(indirizzo(decise.ultima));
        }
        return;
    }
    const comando = quale(evento, ["rivedi.approva", "rivedi.rifiuta", "rivedi.dopo", "rivedi.prima"]);
    if (comando === "rivedi.approva") {
        if (scelta && scelta.ci_sono && !bloccate.has(scelta.id)) { evento.preventDefault(); decidi("approva"); }
    } else if (comando === "rivedi.rifiuta") {
        if (scelta && !bloccate.has(scelta.id)) { evento.preventDefault(); decidi("rifiuta"); }
    } else if (comando === "rivedi.dopo" || comando === "rivedi.prima") {
        if (scelta && ordine.length > 1 && !suUnCursore(evento.target)) {
            evento.preventDefault();
            decidi(comando === "rivedi.dopo" ? "dopo" : "prima");
        }
    } else if (confronto) {
        confronto.tasto(evento);
    }
});

if (scelta) {
    avvia();
    aspettaLArchivio(scelta.file_id);
    aggiornaLOrdine().then(preparaIVicini);
    setInterval(() => { if (!document.hidden && !staDecidendo) aggiornaLOrdine(); }, 15000);
}
