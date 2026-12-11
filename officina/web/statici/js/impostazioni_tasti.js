import { leggiDatiIncorporati, manda } from "/statici/js/comune.js";
import { aParole, aggiorna, combinazione, tastiDi } from "/statici/js/tasti.js";

const dati = leggiDatiIncorporati("dati-tasti-pagina");
const elenco = document.querySelector("[data-tasti-elenco]");
const detto = document.querySelector("[data-tasti-detto]");
const QUANTI_PER_COMANDO = 4;

let cambiati = new Set(dati ? dati.cambiati : []);
let ascolto = null;

const comandi = new Map();
if (dati) dati.zone.forEach((zona) => zona.comandi.forEach((c) => comandi.set(c.id, { ...c, zona: zona.zona, nomeZona: zona.nome })));

function crea(tag, classe, testo) {
    const pezzo = document.createElement(tag);
    if (classe) pezzo.className = classe;
    if (testo !== undefined) pezzo.textContent = testo;
    return pezzo;
}

function bottone(testo, quando) {
    const b = crea("button", "tasto-comando piccolo nudo", testo);
    b.type = "button";
    b.addEventListener("click", quando);
    return b;
}

function di(testo, male = false) {
    if (!detto) return;
    detto.textContent = testo;
    detto.classList.toggle("tk-male", male);
}

function chiLoUsa(id, combo) {
    const mio = comandi.get(id);
    for (const altro of comandi.values()) {
        if (altro.id !== id && altro.zona === mio.zona && tastiDi(altro.id).includes(combo)) return altro;
    }
    return null;
}

async function salva(id, tasti, togli = false) {
    try {
        const risposta = await manda("/api/tasti", { id, tasti, togli_dagli_altri: togli });
        cambiati = new Set(risposta.cambiati);
        aggiorna(risposta.tasti);
        di("Salvato.");
    } catch (errore) {
        di(errore.message, true);
    }
    ascolto = null;
    disegna();
}

function smettiDiAscoltare() {
    ascolto = null;
    disegna();
}

function riga(comando) {
    const r = crea("div", "tk-riga");
    r.dataset.comando = comando.id;
    r.append(crea("div", "tk-nome", comando.nome));
    const tasti = crea("div", "tk-tasti");
    tastiDi(comando.id).forEach((combo) => {
        const pezzo = crea("span", "pillola tk-tasto");
        pezzo.append(crea("kbd", "", aParole(combo)));
        if (!comando.fisso) {
            const via = crea("button", "", "×");
            via.type = "button";
            via.title = `Togli ${aParole(combo)}`;
            via.setAttribute("aria-label", `Togli ${aParole(combo)}`);
            via.addEventListener("click", () => salva(comando.id, tastiDi(comando.id).filter((t) => t !== combo)));
            pezzo.append(via);
        }
        tasti.append(pezzo);
    });
    if (!tastiDi(comando.id).length) tasti.append(crea("span", "tk-fisso", "nessun tasto"));
    r.append(tasti);
    const azioni = crea("div", "tk-azioni");
    if (comando.fisso) {
        azioni.append(crea("span", "minuscolo tk-fisso", "non si cambia"));
    } else if (ascolto && ascolto.id === comando.id && !ascolto.domanda) {
        azioni.append(crea("span", "tk-ascolta", "Premi il tasto…"));
        azioni.append(bottone("Annulla", smettiDiAscoltare));
    } else {
        const aggiungi = bottone("Aggiungi tasto", () => { ascolto = { id: comando.id }; di(""); disegna(); });
        aggiungi.disabled = tastiDi(comando.id).length >= QUANTI_PER_COMANDO;
        if (aggiungi.disabled) aggiungi.title = `Al massimo ${QUANTI_PER_COMANDO} tasti per comando`;
        azioni.append(aggiungi);
        if (cambiati.has(comando.id)) azioni.append(bottone("Di partenza", () => prova(comando.id, null)));
    }
    r.append(azioni);
    if (ascolto && ascolto.id === comando.id && ascolto.domanda) {
        const { combo, altro, tasti } = ascolto.domanda;
        const domanda = crea("div", "tk-domanda");
        domanda.append(crea("span", "", `«${aParole(combo)}» lo usa già «${altro.nome}». `));
        domanda.append(bottone("Usalo qui e toglilo da là", () => salva(comando.id, tasti, true)));
        domanda.append(bottone("Annulla", smettiDiAscoltare));
        r.append(domanda);
    }
    return r;
}

function disegna() {
    if (!dati || !elenco) return;
    const zone = dati.zone.map((zona) => {
        const blocco = crea("div", "riquadro tk-zona");
        blocco.dataset.zona = zona.zona;
        blocco.append(crea("h3", "", zona.nome));
        zona.comandi.forEach((c) => blocco.append(riga(comandi.get(c.id))));
        return blocco;
    });
    elenco.replaceChildren(...zone);
}

function ascolta(evento) {
    if (!ascolto || ascolto.domanda) return;
    evento.preventDefault();
    evento.stopImmediatePropagation();
    if (evento.type !== "keydown") return;
    if (evento.key === "Escape") { smettiDiAscoltare(); return; }
    const combo = combinazione(evento);
    if (!combo) return;
    const id = ascolto.id;
    if (tastiDi(id).includes(combo)) { di(`«${aParole(combo)}» c'è già.`); smettiDiAscoltare(); return; }
    prova(id, [...tastiDi(id), combo]);
}

function prova(id, tasti) {
    const voluti = tasti || comandi.get(id).predefiniti;
    for (const combo of voluti) {
        if (tastiDi(id).includes(combo)) continue;
        const altro = chiLoUsa(id, combo);
        if (altro && altro.fisso) {
            di(`«${aParole(combo)}» serve già a «${altro.nome}», che non si cambia.`, true);
            smettiDiAscoltare();
            return;
        }
        if (altro) {
            ascolto = { id, domanda: { combo, altro, tasti } };
            disegna();
            return;
        }
    }
    salva(id, tasti);
}

window.addEventListener("keydown", ascolta, true);
window.addEventListener("keyup", ascolta, true);

document.querySelector("[data-tasti-tutti-da-capo]")?.addEventListener("click", async () => {
    try {
        const risposta = await manda("/api/tasti", { tutti_da_capo: true });
        cambiati = new Set(risposta.cambiati);
        aggiorna(risposta.tasti);
        di("Tutti i tasti sono tornati quelli di partenza.");
    } catch (errore) {
        di(errore.message, true);
    }
    ascolto = null;
    disegna();
});

disegna();
