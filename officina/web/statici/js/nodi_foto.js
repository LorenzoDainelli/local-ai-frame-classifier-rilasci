import { copiaDa, incolla, quandoCambiano, quantiCopiati } from "./appunti_nodi.js";
import { e as tastoDi, usaZona } from "./tasti.js";
import { chiedi, qualcosaSopraLaPagina, siStaScrivendo } from "./comune.js";

usaZona("scatto");

function fatto(tag, classe, testo) {
    const pezzo = document.createElement(tag);
    if (classe) pezzo.className = classe;
    if (testo !== undefined) pezzo.textContent = testo;
    return pezzo;
}

function parte(nome, quanti) {
    const blocco = fatto("section", "fn-parte");
    const testa = fatto("h3", "fn-parte-nome");
    testa.append(fatto("i"), document.createTextNode(nome), fatto("span", "", String(quanti)));
    blocco.append(testa);
    return blocco;
}

function voce(percorso, nome, proposta) {
    const riga = fatto("div", "fn-voce" + (proposta ? " proposta" : ""));
    if (percorso) riga.append(fatto("small", "", percorso));
    riga.append(fatto("b", "", nome));
    return riga;
}

function vuoto(testo) {
    return fatto("p", "fn-vuoto", testo);
}

function disegna(elenco, dati) {
    const nodi = dati.nodi || [];
    const persone = dati.persone || [];
    const luoghi = dati.luoghi || [];
    elenco.replaceChildren();

    const tipologia = parte("Tipologia", nodi.length);
    if (nodi.length) {
        [...nodi].sort((a, b) => (a.origine === "utente" ? 0 : 1) - (b.origine === "utente" ? 0 : 1))
            .forEach((nodo) => tipologia.append(voce(nodo.percorso, nodo.nome, nodo.origine !== "utente")));
    } else tipologia.append(vuoto("Nessun nodo."));

    const gente = parte("Persone", persone.length);
    if (persone.length) {
        const fila = fatto("div", "fn-persone");
        persone.forEach((persona) => {
            const pillola = fatto("span", "fn-persona");
            if (persona.faccia || persona.volto) {
                const volto = fatto("img");
                volto.src = `${persona.faccia || `/volto/${persona.volto}`}?lato=80`;
                volto.alt = "";
                volto.loading = "lazy";
                pillola.append(volto);
            } else pillola.append(fatto("i"));
            pillola.append(document.createTextNode(persona.nome));
            fila.append(pillola);
        });
        gente.append(fila);
    } else gente.append(vuoto(dati.nessuna_persona ? "Nessuna persona in questo scatto." : "Nessuna persona ancora."));

    const posto = parte("Luogo", luoghi.length);
    if (luoghi.length) luoghi.forEach((luogo) => posto.append(voce(luogo.percorso, luogo.nome, false)));
    else posto.append(vuoto(dati.non_so ? "Luogo segnato come «non so»." : "Nessun luogo ancora."));

    elenco.append(tipologia, gente, posto);
    return nodi.length + persone.length + luoghi.length;
}

export function preparaNodi() {
    const pannello = document.getElementById("ft-nodi");
    const apri = document.querySelector("[data-apri-nodi]");
    if (!pannello || !apri) return;
    const scatto = Number(pannello.dataset.scatto);
    const pagina = document.querySelector("[data-foto-aperta]");
    const elenco = pannello.querySelector("[data-elenco-nodi]");
    const avviso = pannello.querySelector("[data-avviso-nodi]");
    const quanti = apri.querySelector("[data-quanti-nodi]");
    const modifica = pannello.querySelector("[data-modifica-nodi]");
    const tastoCopia = pannello.querySelector("[data-copia-nodi]");
    const tastoIncolla = pannello.querySelector("[data-incolla-nodi]");
    const appunti = pannello.querySelector("[data-appunti]");

    const scrivi = (testo) => { avviso.textContent = testo; avviso.hidden = !testo; };

    const carica = async () => {
        let dati;
        try {
            dati = await chiedi(`/api/scatti/${scatto}/nodi`);
        } catch (errore) {
            scrivi(errore.message);
            return;
        }
        scrivi("");
        const tutti = disegna(elenco, dati);
        quanti.textContent = tutti ? ` · ${tutti}` : "";
        tastoCopia.disabled = !(dati.nodi || []).length;
    };

    let preparata = false;
    const preparaEtichettatura = () => {
        if (preparata || !modifica) return;
        preparata = true;
        const segno = document.createElement("link");
        segno.rel = "prefetch";
        segno.href = modifica.getAttribute("href");
        document.head.append(segno);
    };

    const segna = (aperto) => {
        if (aperto) document.dispatchEvent(new CustomEvent("ft-apre", { detail: "nodi" }));
        pannello.hidden = !aperto;
        pagina?.classList.toggle("con-info", aperto || !document.getElementById("ft-info")?.hidden);
        apri.setAttribute("aria-expanded", String(aperto));
        if (aperto) preparaEtichettatura();
        try { localStorage.setItem("ft.nodi", aperto ? "1" : "0"); } catch (errore) {  }
    };
    document.addEventListener("ft-apre", (evento) => { if (evento.detail !== "nodi" && !pannello.hidden) segna(false); });

    apri.addEventListener("click", () => segna(pannello.hidden));
    pannello.querySelector("[data-chiudi-nodi]").addEventListener("click", () => { segna(false); apri.focus(); });
    document.addEventListener("keydown", (evento) => {
        if (!tastoDi(evento, "scatto.nodi")) return;
        if (siStaScrivendo(evento.target) || qualcosaSopraLaPagina() || document.querySelector("dialog[open]")) return;
        evento.preventDefault();
        segna(pannello.hidden);
    });
    apri.dataset.pronto = "1";

    tastoCopia.addEventListener("click", async () => {
        try { await copiaDa(scatto); scrivi(""); } catch (errore) { scrivi(errore.message); }
    });
    tastoIncolla.addEventListener("click", async () => {
        try {
            const fatto = await incolla({ scatti: [scatto] });
            if (fatto) await carica();
        } catch (errore) {
            scrivi(errore.message);
        }
    });
    quandoCambiano((copia) => {
        appunti.hidden = !copia;
        appunti.textContent = copia ? quantiCopiati(copia) : "";
        appunti.title = copia ? copia.nodi.map((voce) => voce.nome).join(", ") : "";
        tastoIncolla.disabled = !copia;
    });
    window.addEventListener("pageshow", (evento) => { if (evento.persisted) carica(); });

    let ricordato = false;
    try { ricordato = localStorage.getItem("ft.nodi") === "1"; } catch (errore) {  }
    carica();
    if (ricordato) segna(true);
}
