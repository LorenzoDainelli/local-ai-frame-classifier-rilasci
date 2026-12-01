import { scattiAParole } from "/statici/js/comune.js";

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

export function giornoAParole(giorno, conIlNome = false) {
    if (!giorno) return "";
    const [anno, mese, di] = giorno.split("-").map(Number);
    if (!anno || !mese || !di) return giorno;
    if (conIlNome) {
        const data = new Date(anno, mese - 1, di);
        const nome = data.toLocaleDateString("it-IT", { weekday: "long" });
        return `${nome} ${di} ${MESI[mese - 1]} ${anno}`;
    }
    return `${di} ${MESI[mese - 1]} ${anno}`;
}

export function periodoBreve(voce) {
    if (!voce.dal) return "";
    const da = voce.dal.slice(0, 4);
    const a = voce.al ? voce.al.slice(0, 4) : da;
    return da === a ? da : `${da} – ${a}`;
}

export function crea(tag, classe, testo) {
    const elemento = document.createElement(tag);
    if (classe) elemento.className = classe;
    if (testo !== undefined && testo !== null) elemento.textContent = testo;
    return elemento;
}

export function avvisa(testo, male = false, mossa = null) {
    const esito = $("lu-esito");
    esito.replaceChildren(crea("span", "", testo));
    if (mossa) {
        const tasto = crea("button", "tasto-comando nudo piccolo lu-annulla", "Annulla");
        tasto.type = "button";
        tasto.dataset.annulla = String(mossa);
        esito.append(tasto);
    }
    esito.classList.toggle("male", male);
    esito.hidden = !testo;
    clearTimeout(avvisa.timer);
    if (testo) avvisa.timer = setTimeout(() => { esito.hidden = true; }, mossa ? 20000 : (male ? 9000 : 5000));
}

export function comeTornato(esito) {
    const parti = [esito.rimessi ? `${scattiAParole(esito.rimessi)} ${esito.rimessi === 1 ? "è tornato" : "sono tornati"} com'erano.` : "Annullato."];
    if (esito.rimasti) {
        parti.push(`${scattiAParole(esito.rimasti)} nel frattempo ${esito.rimasti === 1 ? "è stato cambiato" : "sono stati cambiati"}: ${esito.rimasti === 1 ? "resta" : "restano"} dove li hai messi.`);
    }
    return parti.join(" ");
}

export function indiceDeiLuoghi(luoghi) {
    const perId = new Map(luoghi.map((voce) => [voce.id, voce]));
    const perPercorso = new Map();
    const elenco = $("lu-tutti");
    elenco.replaceChildren();
    for (const voce of luoghi) {
        const completo = nomeCompleto(voce);
        perPercorso.set(semplice(completo), voce.id);
        if (!perPercorso.has(semplice(voce.nome))) perPercorso.set(semplice(voce.nome), voce.id);
        const scelta = document.createElement("option");
        scelta.value = completo;
        elenco.append(scelta);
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
