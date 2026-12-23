import { numeroAParole, scattiAParole } from "/statici/js/comune.js";

export const $ = (id) => document.getElementById(id);
export const SEPARATORE = " › ";
const MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
    "agosto", "settembre", "ottobre", "novembre", "dicembre"];
const CHIAVE_ESITO = "officina.luoghi.esito";

export function nomeCompleto(voce) {
    return voce.percorso ? `${voce.percorso}${SEPARATORE}${voce.nome}` : voce.nome;
}

export function semplice(testo) {
    return String(testo || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLocaleLowerCase("it-IT");
}

export function momentoAParole(istante) {
    const quando = new Date(istante || "");
    if (Number.isNaN(quando.getTime())) return "";
    const ora = quando.toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
    return `${quando.getDate()} ${MESI[quando.getMonth()]} ${quando.getFullYear()}, ${ora}`;
}

export function crea(tag, classe, testo) {
    const elemento = document.createElement(tag);
    if (classe) elemento.className = classe;
    if (testo !== undefined && testo !== null) elemento.textContent = testo;
    return elemento;
}

export function tessera(voce, colPercorso = false) {
    const scheda = crea("a", "lu-tessera");
    scheda.href = `/luoghi/${Number(voce.id)}`;
    scheda.dataset.id = String(voce.id);
    const foto = crea("span", "lu-tessera-foto");
    if (voce.copertina) {
        const immagine = document.createElement("img");
        immagine.src = `/miniatura/${Number(voce.copertina)}`;
        immagine.alt = "";
        immagine.loading = "lazy";
        immagine.decoding = "async";
        foto.append(immagine);
    } else {
        foto.append($("lu-segno-luogo").content.cloneNode(true));
    }
    scheda.append(foto, crea("b", "", voce.nome));
    if (colPercorso && voce.percorso) scheda.append(crea("span", "piccolo tenue lu-tessera-dove", voce.percorso));
    scheda.append(crea("span", "tenue numeri", `${numeroAParole(voce.scatti)} foto`));
    return scheda;
}

export function avvisa(testo, male = false, mossa = null, resta = false) {
    const esito = $("lu-esito");
    esito.replaceChildren(crea("span", "", testo));
    if (mossa) {
        const tasto = crea("button", "lu-annulla", "Annulla");
        tasto.type = "button";
        tasto.dataset.annulla = String(mossa);
        esito.append(tasto);
    }
    esito.classList.toggle("male", male);
    esito.hidden = !testo;
    clearTimeout(avvisa.timer);
    if (testo && !resta) avvisa.timer = setTimeout(() => { esito.hidden = true; }, mossa ? 20000 : (male ? 9000 : 5000));
}

export function comeTornato(esito) {
    const parti = [esito.rimessi ? `${scattiAParole(esito.rimessi)} ${esito.rimessi === 1 ? "è tornato com'era" : "sono tornati com'erano"}.` : (esito.rimasti ? "Non ho rimesso niente." : "Annullato.")];
    if (esito.rimasti) {
        parti.push(`${scattiAParole(esito.rimasti)} nel frattempo ${esito.rimasti === 1 ? "è stato cambiato" : "sono stati cambiati"}: ${esito.rimasti === 1 ? "resta" : "restano"} com'${esito.rimasti === 1 ? "è" : "sono"}.`);
    }
    return parti.join(" ");
}

export function indiceDeiLuoghi(luoghi) {
    const perId = new Map(luoghi.map((voce) => [voce.id, voce]));
    const perPercorso = new Map();
    for (const voce of luoghi) {
        const completo = nomeCompleto(voce);
        perPercorso.set(semplice(completo), voce.id);
        if (!perPercorso.has(semplice(voce.nome))) perPercorso.set(semplice(voce.nome), voce.id);
    }
    function luogoScritto(testo) {
        const pulito = semplice(String(testo || "").trim());
        if (!pulito) return null;
        if (perPercorso.has(pulito)) return perPercorso.get(pulito);
        const simili = luoghi.filter((voce) => semplice(voce.nome) === pulito);
        return simili.length === 1 ? simili[0].id : undefined;
    }
    return { perId, luogoScritto };
}

export function vaiCon(indirizzo, testo, mossa = null) {
    try { sessionStorage.setItem(CHIAVE_ESITO, JSON.stringify({ testo, mossa, quando: Date.now() })); } catch (errore) { }
    window.location.href = indirizzo;
}

export function esitoArrivato() {
    let dato = null;
    try {
        dato = JSON.parse(sessionStorage.getItem(CHIAVE_ESITO) || "null");
        sessionStorage.removeItem(CHIAVE_ESITO);
    } catch (errore) { }
    if (dato && dato.testo && Date.now() - Number(dato.quando || 0) < 60000) avvisa(dato.testo, false, dato.mossa);
}
