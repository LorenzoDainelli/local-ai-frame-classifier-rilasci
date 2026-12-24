import { aPezzi, quantiPerVista } from "./a_pezzi.js";
import { chiedi, manda, numeroAParole } from "./comune.js";
import { conLeDomande } from "./migliora.js";

const riquadro = document.getElementById("qualita");

const FONTI = [
    ["iphone", "iPhone"], ["snapchat", "Snapchat"], ["whatsapp", "WhatsApp"],
    ["instagram", "Instagram"], ["schermata", "Screenshot"], ["altro", "Altro"],
];
const VOTI = [
    ["bassa", "Bassa", "sotto 720"], ["media", "Media", "HD"],
    ["alta", "Alta", "Full HD e 2K"], ["massima", "Massima", "4K"],
];
const NOMI_DEI_TIPI = { video: "Video", live: "Live" };

const SPUNTA = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">'
    + '<path d="M6 12.5l4 4 8-9" pathLength="1"/></svg>';

const scelta = { fonti: new Set(), voti: new Set(), tipo: "" };
let selezionati = new Set();
let visibili = [];
let ultimaTabella = null;
let giro = 0;
let daMostrare = [];
let mostrate = 0;
let pezzi = null;
let sceltaDisegnata = "";

function trova(nome) {
    return riquadro.querySelector(`[${nome}]`);
}

function indirizzo() {
    const parti = new URLSearchParams({
        fonti: [...scelta.fonti].join(","),
        voti: [...scelta.voti].join(","),
        tipo: scelta.tipo,
    });
    return `/api/miglioramento/qualita?${parti}`;
}

function scriviIlControllo(stato) {
    const fatti = stato.fatti || 0;
    const totale = stato.totale || 0;
    const quota = totale ? Math.round(fatti * 100 / totale) : 0;
    trova("data-controllo-fatto").style.width = `${stato.sta_lavorando ? quota : 100}%`;
    const pezzi = [];
    if (stato.sta_lavorando) {
        pezzi.push(totale ? `Sto controllando: ${numeroAParole(fatti)} di ${numeroAParole(totale)}` : "Comincio…");
    } else {
        pezzi.push(fatti < totale
            ? `Fermato: controllati ${numeroAParole(fatti)} di ${numeroAParole(totale)}`
            : `Fatto: controllati ${numeroAParole(fatti)}`);
    }
    if (stato.corretti) pezzi.push(`${numeroAParole(stato.corretti)} con la misura sbagliata, corretta`);
    if (stato.non_si_aprono) pezzi.push(`${numeroAParole(stato.non_si_aprono)} non si aprono`);
    if (!stato.sta_lavorando && !stato.corretti && !stato.non_si_aprono && fatti) pezzi.push("tutto era già giusto");
    trova("data-controllo-detto").textContent = stato.guasto || pezzi.join(" · ");
}

async function segui(stato) {
    const zona = trova("data-controllo");
    const tasto = trova("data-proponi");
    zona.hidden = false;
    tasto.disabled = true;
    tasto.textContent = "Sto controllando…";
    trova("data-controllo-ferma").hidden = false;
    scriviIlControllo(stato);
    while (stato.sta_lavorando) {
        await new Promise((fatto) => setTimeout(fatto, 700));
        try {
            stato = await chiedi("/api/miglioramento/qualita/controllo");
        } catch (errore) {
            trova("data-controllo-detto").textContent = errore.message;
            await new Promise((fatto) => setTimeout(fatto, 5000));
            continue;
        }
        scriviIlControllo(stato);
    }
    trova("data-controllo-ferma").hidden = true;
    tasto.disabled = false;
    tasto.textContent = "Controlla le misure";
    aggiorna();
}

async function controlla() {
    try {
        segui(await manda("/api/miglioramento/qualita/controlla", {}));
    } catch (errore) {
        const zona = trova("data-controllo");
        zona.hidden = false;
        trova("data-controllo-detto").textContent = errore.message;
    }
}

function fermo() {
    return document.body.classList.contains("senza-movimento")
        || matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function anima(elemento, passi, durata, ritardo = 0) {
    if (fermo()) return null;
    return elemento.animate(passi, {
        duration: durata, delay: ritardo, fill: "backwards", easing: "cubic-bezier(.2, .8, .2, 1)",
    });
}

function conta(elemento, quanti, ritardo) {
    if (fermo()) return;
    const inizio = performance.now() + ritardo;
    const passo = (adesso) => {
        const quota = Math.min(1, Math.max(0, (adesso - inizio) / 560));
        elemento.textContent = numeroAParole(Math.round(quanti * (1 - (1 - quota) ** 3)));
        if (quota < 1) requestAnimationFrame(passo);
    };
    requestAnimationFrame(passo);
}

function cambia(insieme, valore) {
    if (insieme.has(valore)) insieme.delete(valore);
    else insieme.add(valore);
    aggiorna();
}

function disegnaLaBarra(tabella) {
    const barra = trova("data-voti");
    const prima = !barra.children.length;
    if (prima) {
        barra.append(...VOTI.map(([chiave, nome, misura]) => {
            const tasto = document.createElement("button");
            tasto.type = "button";
            tasto.className = "qa-parte";
            tasto.dataset.voto = chiave;
            const numero = document.createElement("b");
            numero.className = "numeri";
            const scritta = document.createElement("span");
            scritta.textContent = nome;
            const sotto = document.createElement("small");
            sotto.textContent = misura;
            tasto.append(document.createElement("i"), numero, scritta, sotto);
            tasto.addEventListener("click", () => cambia(scelta.voti, chiave));
            return tasto;
        }));
    }
    barra.classList.toggle("scelta", scelta.voti.size > 0);
    [...barra.children].forEach((tasto, i) => {
        const quanti = tabella.voti[i].totale;
        tasto.style.setProperty("--quanti", String(Math.max(quanti, 0.001)));
        tasto.setAttribute("aria-pressed", String(scelta.voti.has(tasto.dataset.voto)));
        const numero = tasto.querySelector("b");
        numero.textContent = numeroAParole(quanti);
        if (!prima) return;
        anima(tasto.firstElementChild, [{ transform: "scaleX(0)" }, { transform: "none" }], 560, i * 90);
        conta(numero, quanti, i * 90);
    });
}

function disegnaFiltri(tabella) {
    const fonti = trova("data-fonti");
    if (!fonti.children.length) {
        fonti.append(...FONTI.map(([chiave, nome]) => {
            const tasto = document.createElement("button");
            tasto.type = "button";
            tasto.className = "qa-filtro";
            tasto.dataset.fonte = chiave;
            tasto.textContent = nome;
            tasto.addEventListener("click", () => cambia(scelta.fonti, chiave));
            return tasto;
        }));
    }
    [...fonti.children].forEach((tasto) => {
        const riga = tabella.righe.find((r) => r.fonte === tasto.dataset.fonte);
        const accesa = scelta.fonti.has(tasto.dataset.fonte);
        tasto.hidden = !accesa && !(riga && riga.totale);
        tasto.title = riga ? numeroAParole(riga.totale) : "";
        tasto.setAttribute("aria-pressed", String(accesa));
    });
    riquadro.querySelectorAll("[data-tipo]").forEach((tasto) => {
        tasto.setAttribute("aria-pressed", String(tasto.dataset.tipo === scelta.tipo));
    });
}

function scriviLaScelta() {
    const tutti = visibili.length > 0 && visibili.every((id) => selezionati.has(id));
    const tastoTutti = trova("data-tutti");
    tastoTutti.disabled = visibili.length === 0;
    tastoTutti.textContent = tutti ? "Togli la scelta" : "Scegli tutti";
    const metti = trova("data-metti");
    metti.disabled = selezionati.size === 0;
    const molo = trova("data-molo");
    molo.classList.toggle("su", selezionati.size > 0);
    molo.inert = selezionati.size === 0;
    if (selezionati.size) {
        const scelti = trova("data-scelti");
        const parole = selezionati.size === 1 ? "1 scelto" : `${numeroAParole(selezionati.size)} scelti`;
        if (scelti.textContent !== parole) {
            scelti.textContent = parole;
            anima(scelti, [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], 180);
        }
    }
    let cambiate = 0;
    trova("data-griglia").querySelectorAll(".qa-scheda").forEach((scheda) => {
        const dentro = selezionati.has(Number(scheda.dataset.scatto));
        if (scheda.classList.contains("scelta-attiva") === dentro) return;
        scheda.style.setProperty("--ritardo", `${Math.min(cambiate, 20) * 18}ms`);
        cambiate += 1;
        scheda.classList.toggle("scelta-attiva", dentro);
        scheda.querySelector(".qa-spunta").setAttribute("aria-pressed", String(dentro));
    });
}

function cambiaUno(scatto) {
    if (selezionati.has(scatto)) selezionati.delete(scatto);
    else selezionati.add(scatto);
    scriviLaScelta();
}

function scheda(voce) {
    const scheda = document.createElement("div");
    const dentro = selezionati.has(voce.scatto);
    scheda.className = "qa-scheda" + (dentro ? " scelta-attiva" : "");
    scheda.dataset.scatto = String(voce.scatto);
    scheda.style.setProperty("--forma", String(Math.min(2, Math.max(0.56, voce.forma || 1))));
    const immagine = document.createElement("img");
    immagine.src = `/miniatura/${voce.file}`;
    immagine.alt = "";
    immagine.loading = "lazy";
    const descrizione = [voce.nome_voto, `${voce.lato}p`, voce.nome_fonte,
        NOMI_DEI_TIPI[voce.genere] || (voce.video ? "Video" : "")].filter(Boolean).join(" · ");
    const dice = document.createElement("span");
    dice.className = "qa-dice" + (voce.video ? " qa-video" : "");
    dice.textContent = descrizione;
    const spunta = document.createElement("button");
    spunta.type = "button";
    spunta.className = "qa-spunta";
    spunta.setAttribute("aria-label", `Scegli, ${descrizione}`);
    spunta.setAttribute("aria-pressed", String(dentro));
    spunta.innerHTML = `<span>${SPUNTA}</span>`;
    spunta.addEventListener("click", () => cambiaUno(voce.scatto));
    const apri = document.createElement("a");
    apri.className = "qa-apri";
    apri.href = `/scatto/${voce.scatto}`;
    apri.textContent = "Apri";
    scheda.append(immagine, dice, spunta, apri);
    return scheda;
}

function aggiungiSchede(quante) {
    const fino = Math.min(daMostrare.length, mostrate + quante);
    trova("data-griglia").append(...daMostrare.slice(mostrate, fino).map(scheda));
    mostrate = fino;
    return mostrate < daMostrare.length;
}

function disegnaGriglia(voci, stessaScelta) {
    const griglia = trova("data-griglia");
    visibili = [...new Set(voci.map((voce) => voce.scatto))];
    const presenti = new Set(visibili);
    selezionati = new Set([...selezionati].filter((id) => presenti.has(id)));
    const prima = stessaScelta ? mostrate : 0;
    daMostrare = voci;
    mostrate = 0;
    griglia.replaceChildren();
    aggiungiSchede(1);
    if (griglia.firstElementChild) {
        aggiungiSchede(Math.max(prima, quantiPerVista(griglia, griglia.firstElementChild)) - 1);
    }
    if (!stessaScelta) {
        [...griglia.children].slice(0, 24).forEach((una, i) => anima(una,
            [{ opacity: 0, transform: "translateY(14px) scale(.95)" }, { opacity: 1, transform: "none" }], 560, i * 28));
    }
    if (pezzi) pezzi.segui();
    else pezzi = aPezzi(griglia, { ultimo: () => griglia.lastElementChild, aggiungi: aggiungiSchede });
    scriviLaScelta();
}

async function aggiorna() {
    const mio = ++giro;
    let risposta;
    try {
        risposta = await chiedi(indirizzo());
    } catch (errore) {
        trova("data-quanti").textContent = errore.message;
        return;
    }
    if (mio !== giro) return;
    ultimaTabella = risposta.tabella;
    trova("data-bassi").textContent = numeroAParole(ultimaTabella.bassi);
    trova("data-totale").textContent = numeroAParole(ultimaTabella.totale);
    const senza = trova("data-senza-misura");
    senza.hidden = !risposta.senza_misura;
    senza.textContent = risposta.senza_misura
        ? ` · ${numeroAParole(risposta.senza_misura)} ancora da misurare` +
          (risposta.misurati_ora ? ", li sto misurando" : "")
        : "";
    if (risposta.misurati_ora && risposta.senza_misura) {
        setTimeout(() => { if (mio === giro) aggiorna(); }, 600);
    }
    disegnaLaBarra(ultimaTabella);
    disegnaFiltri(ultimaTabella);
    const chiesta = indirizzo();
    disegnaGriglia(risposta.voci, chiesta === sceltaDisegnata);
    sceltaDisegnata = chiesta;
    const quanti = risposta.quanti;
    trova("data-quanti").textContent = quanti === 1
        ? "1 scatto con questi filtri"
        : `${numeroAParole(quanti)} scatti con questi filtri`;
}

let rinfreschi = 0;

function volano() {
    if (fermo()) return;
    const arrivo = riquadro.closest(".pagina-miglioramento").querySelector(".mg-testa").getBoundingClientRect();
    const alto = Math.max(90, arrivo.bottom + 120);
    [...riquadro.querySelectorAll(".qa-scheda.scelta-attiva img")]
        .map((img) => [img, img.getBoundingClientRect()])
        .filter(([img, r]) => img.naturalWidth && r.bottom > 0 && r.top < innerHeight)
        .slice(0, 10).forEach(([img, r], i) => {
            const copia = img.cloneNode();
            copia.className = "mg-vola";
            copia.setAttribute("aria-hidden", "true");
            Object.assign(copia.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
            document.body.append(copia);
            const x = arrivo.left + arrivo.width * 0.3 - r.left - r.width / 2;
            const y = alto - r.top - r.height / 2;
            const volo = copia.animate([
                { opacity: 1, transform: "none" }, { opacity: 1, offset: 0.6 },
                { opacity: 0, transform: `translate(${x}px, ${y}px) scale(.35)` },
            ], { duration: 560, delay: i * 40, easing: "cubic-bezier(.5, 0, .2, 1)", fill: "both" });
            volo.onfinish = () => copia.remove();
            volo.oncancel = volo.onfinish;
        });
}

async function rinfrescaLaCoda() {
    let nuova;
    try {
        const risposta = await fetch("/miglioramento", { cache: "no-store" });
        if (!risposta.ok) throw new Error(String(risposta.status));
        nuova = new DOMParser().parseFromString(await risposta.text(), "text/html");
    } catch (errore) {
        location.reload();
        return;
    }
    const vecchia = document.querySelector(".pagina-miglioramento");
    const fresca = nuova.querySelector(".pagina-miglioramento");
    const posto = fresca?.querySelector("#qualita");
    const datiNuovi = nuova.getElementById("dati-miglioramento");
    const datiVecchi = document.getElementById("dati-miglioramento");
    if (!vecchia || !posto || !datiNuovi || !datiVecchi) {
        location.reload();
        return;
    }
    const zona = vecchia.closest(".zona-principale");
    const altezza = zona ? zona.scrollTop : 0;
    const adottata = document.adoptNode(fresca);
    const testa = vecchia.querySelector(".mg-testa");
    if (testa) adottata.querySelector(".mg-testa")?.replaceWith(testa);
    if (!vecchia.querySelector(".mg-lavoro")) adottata.querySelector(".mg-lavoro")?.classList.add("appare");
    adottata.querySelector("#qualita").replaceWith(riquadro);
    vecchia.replaceWith(adottata);
    if (zona) zona.scrollTop = altezza;
    datiVecchi.textContent = datiNuovi.textContent;
    document.dispatchEvent(new CustomEvent("miglioramento-rinfrescato"));
    rinfreschi += 1;
    await import(`./miglioramento.js?rinfresco=${rinfreschi}`);
}

if (riquadro) {
    trova("data-proponi").addEventListener("click", controlla);
    trova("data-controllo-ferma").addEventListener("click", async () => {
        await manda("/api/miglioramento/qualita/ferma", {}).catch(() => null);
    });
    chiedi("/api/miglioramento/qualita/controllo").then((stato) => {
        if (stato.sta_lavorando) segui(stato);
    }, () => {});
    riquadro.querySelectorAll("[data-tipo]").forEach((tasto) => {
        tasto.addEventListener("click", () => {
            scelta.tipo = tasto.dataset.tipo;
            aggiorna();
        });
    });
    trova("data-tutti").addEventListener("click", () => {
        const tutti = visibili.length > 0 && visibili.every((id) => selezionati.has(id));
        selezionati = tutti ? new Set() : new Set(visibili);
        scriviLaScelta();
    });
    trova("data-lascia").addEventListener("click", () => {
        selezionati = new Set();
        scriviLaScelta();
    });
    document.addEventListener("miglioramento-cambiato", async () => {
        await rinfrescaLaCoda();
        aggiorna();
    });
    trova("data-metti").addEventListener("click", async (evento) => {
        const tasto = evento.currentTarget;
        tasto.disabled = true;
        const detto = trova("data-detto");
        try {
            const esito = await conLeDomande("/api/miglioramento/qualita/metti", {
                fonti: [...scelta.fonti], voti: [...scelta.voti], tipo: scelta.tipo,
                scatti: [...selezionati],
            });
            detto.textContent = esito.detto;
            if (esito.messi) {
                volano();
                try { sessionStorage.setItem("miglioramento.scheda", "ora"); } catch (errore) { detto.hidden = false; }
            }
            selezionati = new Set();
            if (esito.messi) await rinfrescaLaCoda();
        } catch (errore) {
            detto.textContent = errore.message;
        } finally {
            scriviLaScelta();
        }
    });
    aggiorna();
}
