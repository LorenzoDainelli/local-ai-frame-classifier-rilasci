import { copiaDalTasto } from "/statici/js/appunti.js";
import { chiedi, tono } from "/statici/js/comune.js";
import { chiediSeSi } from "/statici/js/finestrina.js";
import { e as tastoDi, nomeDi } from "/statici/js/tasti.js";

const LATO_DI_LAVORO = 2048;
const COLORE = (nome = "--sagoma") => tono(nome) + "6B";
const BORDO = (nome = "--sagoma") => tono(nome) + "F2";
const TINTE = ["--sagoma", "--sagoma-2", "--sagoma-3", "--sagoma-4", "--sagoma-5", "--sagoma-6"];
const STRUMENTI = [
    ["clic", "Clic", "sagome.clic", "Clic sinistro sulla cosa: SAM fa la sagoma. Altri clic la allargano; Shift+clic fa un pezzo staccato; clic destro (o Alt+clic) toglie un pezzo"],
    ["pennello", "Pennello", "sagome.pennello", "Disegna a mano: aggiunge alla sagoma. Alt mentre disegni per togliere"],
    ["gomma", "Gomma", "sagome.gomma", "Toglie dalla sagoma quello che ci passi sopra"],
    ["contorno", "Contorno", "sagome.contorno", "Gira intorno alla cosa: si riempie quando lasci. Alt mentre giri per togliere"],
];

const STATI_IN_CORSO = ["in_coda", "in_lavoro"];
const CARICA_MS_DI_PARTENZA = 160;
const PASSO_MS_DI_PARTENZA = 250;
const PASSO_CONTINUO_MS = 2000;
const PESO_DEL_NUOVO = 0.3;
const AVANTI_MINIMI = 2;
const AVANTI_MASSIMI = 12;
const INDIETRO = 2;
const OGNI_QUANTO = 700;
const BLOCCO_DEL_SEGUITO = 100;
const MARGINE_DI_PARTENZA = 50;
const ALTRI_PIENI = "40";
const ALTRI_BORDI = "B3";
const FIGURE_TENUTE = 240;
const TENUTO_MS = 400;
const SCORRE_DA_FPS = 8;
const SCORRE_ACCELERA_MS = 2000;
const FPS_SE_NON_SO = 30;
const VOTI_OGNI_MS = 500;
const VOTI_INSIEME = 500;
const ASPETTA_AL_MASSIMO_MS = 1000;

const json = (corpo) => ({
    method: "POST", body: JSON.stringify(corpo), headers: { "Content-Type": "application/json" },
});

function scampa(testo) {
    return String(testo ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function tra(comando) {
    const nome = nomeDi(comando);
    return nome ? ` (${nome})` : "";
}

function aiutoVeloce() {
    const voci = [
        ["sagome.buona", "buona"], ["sagome.non_buona", "non buona"], ["sagome.non_ce", "non c'è"],
        ["sagome.prossimo", "prossimo da controllare"], ["sagome.precedente", "quello prima"],
    ].filter(([id]) => nomeDi(id)).map(([id, cosa]) => `${nomeDi(id)} = ${cosa}`);
    const passo = [nomeDi("sagome.prima"), nomeDi("sagome.dopo")].filter(Boolean).join(" ");
    if (passo) voci.push(`${passo} un fotogramma alla volta`);
    return `Controllo veloce: ${voci.join(", ")}.`;
}

function carica(indirizzo) {
    return new Promise((fatto, sbagliato) => {
        const immagine = new Image();
        immagine.onload = () => fatto(immagine);
        immagine.onerror = () => sbagliato(new Error("immagine"));
        immagine.src = indirizzo;
    });
}

function tela(larga, alta) {
    const c = document.createElement("canvas");
    c.width = larga;
    c.height = alta;
    return c;
}

export function soloIlBianco(img) {
    const c = tela(img.naturalWidth || img.width, img.naturalHeight || img.height);
    const g = c.getContext("2d", { willReadFrequently: true });
    g.drawImage(img, 0, 0);
    const letti = g.getImageData(0, 0, c.width, c.height);
    const d = letti.data;
    for (let i = 0; i < d.length; i += 4) {
        const pieno = d[i + 3] > 127 && d[i] > 127;
        d[i] = d[i + 1] = d[i + 2] = 255;
        d[i + 3] = pieno ? 255 : 0;
    }
    g.putImageData(letti, 0, 0);
    return c;
}

const MODI_RICORDATI = new Map();
const VISTA = { zoom: 1, cx: 0.5, cy: 0.5 };
const ZOOM_MASSIMO = 8;
const ASPETTA_LA_LIVE_MS = 8000;
const PUNTI_MASSIMI = 40e6;
const ASPETTA_LA_FIGURA_MS = 300;

export function apriSagoma({ scatto, nodo, nome, sagoma, foto, quandoCambia, video = false, istante = 0, nodi = [],
    pannello = false, sagomaDi = null, quandoEtichetta = null, quandoSposta = null, proposti = [],
    live = null, quandoLive = null, movimento = null, posto = null, passaggio = null }) {
    const velo = document.createElement("div");
    velo.className = `et-finestrina sg-velo${pannello ? " sg-pannello" : ""}`;
    velo.tabIndex = -1;
    const disegno = `
                    <div class="sg-gruppo">
                        <div class="sg-etichetta">Strumento</div>
                        <div class="sg-strumenti">
                            ${STRUMENTI.map(([chi, testo, comando, aiuto]) => `<button type="button" data-strumento="${chi}" title="${scampa(aiuto)}${tra(comando)}">${testo}${nomeDi(comando) ? `<kbd>${scampa(nomeDi(comando))}</kbd>` : ""}</button>`).join("")}
                        </div>
                        <label class="sg-misura">Grandezza <input type="range" id="sg-raggio" min="2" max="120" value="18"> <span id="sg-raggio-n">18</span></label>
                        <p class="sg-aiuto tenue" id="sg-aiuto"></p>
                    </div>
                    <div class="sg-gruppo">
                        <div class="sg-fila">
                            <button type="button" data-sg="annulla" title="Annulla l'ultimo gesto${tra("sagome.annulla")}">Annulla</button>
                            <button type="button" data-sg="pulisci" title="Ricomincia da zero">Pulisci</button>
                        </div>
                        <label class="sg-spunta"><input type="checkbox" id="sg-bordo" checked> mostra il bordo</label>
                    </div>`;
    const seguiEControllo = `
                            <button type="button" data-sg="segui" id="sg-segui" title="Fai seguire la sagoma per i prossimi ${BLOCCO_DEL_SEGUITO} fotogrammi">Segui di nuovo</button>
                            <button type="button" data-sg="segui-tutto" id="sg-segui-tutto" title="Fai seguire la sagoma fino alla fine del video, anche mentre fai altro" hidden>Segui fino in fondo</button>
                            <button type="button" data-sg="veloce" id="sg-veloce" title="${scampa(aiutoVeloce())}${tra("sagome.controllo")}" hidden>${pannello ? "Controllo" : "Controllo veloce"}<kbd>V</kbd></button>
                            <span class="sg-conta" id="sg-conta" hidden></span>`;
    const legenda = `<div class="sg-legenda tenue"><span class="utente"></span> tua <span class="sicura"></span> seguita <span class="dubbia"></span> da controllare <span class="nonbuona"></span> non buona <span class="persa"></span> persa <span class="assente"></span> non c'è <span class="controllata"></span> già controllata</div>`;
    const lato = pannello ? `
                <aside class="sg-lato">
                    <div class="sg-gruppo">
                        <div class="sg-etichetta">${nodi.some((x) => x.nodo < 0) ? "Nodi e oggetti scelti" : "Nodi scelti in Tipologia"}</div>
                        <div class="sg-elenco" id="sg-elenco" role="list"></div>
                        <div class="sg-sposta" id="sg-sposta" hidden></div>
                    </div>
                    <div class="sg-disegno" id="sg-disegno">${disegno}</div>
                    <div class="sg-gruppo sg-parole" id="sg-parole" hidden></div>
                    <p class="sg-stato" id="sg-stato" role="status" aria-live="polite"></p>
                    <div class="sg-piede">
                        <div class="sg-fila">
                            <button type="button" class="primario" data-sg="salva" id="sg-salva" title="Salva la sagoma${tra("sagome.salva")}">Salva sagoma</button>
                            <button type="button" class="sg-togli" data-sg="togli" id="sg-togli" title="Togli la sagoma salvata (l'etichetta resta)"${sagoma && !video ? "" : " hidden"}>Togli</button>
                        </div>
                        ${video ? `<div class="sg-fila sg-insieme">${seguiEControllo}</div>` : ""}
                        <button type="button" class="sg-togli" data-sg="togli-tutte" id="sg-togli-tutte" title="Toglie le sagome di tutti i nodi, gli oggetti e i fotogrammi di questo scatto">Togli tutte le sagome</button>
                    </div>
                </aside>` : `
                <aside class="sg-lato">${disegno}
                    <p class="sg-stato" id="sg-stato" role="status" aria-live="polite"></p>
                    <div class="sg-piede">
                        <button type="button" class="primario" data-sg="salva" id="sg-salva" title="Salva la sagoma${tra("sagome.salva")}">Salva sagoma</button>
                        <button type="button" class="sg-togli" data-sg="togli" id="sg-togli" title="Togli la sagoma salvata (l'etichetta resta)"${sagoma && !video ? "" : " hidden"}>Togli sagoma</button>
                    </div>
                </aside>`;
    velo.innerHTML = `
        <div class="sg-scheda" role="dialog" aria-modal="true" aria-label="${pannello ? "Sagome e parole" : `Sagoma di ${scampa(nome)}`}">
            <div class="sg-testa">
                <div class="sg-titolo">${pannello
                    ? `<span class="tenue">Sagome e parole ·</span> <b id="sg-nome">${scampa(nome)}</b>`
                    : `<span class="tenue">Sagoma di</span> <b id="sg-nome">${scampa(nome)}</b> <span class="tenue sg-facoltativa">· facoltativa: aiuta l'IA a capire dov'è</span>`}</div>
                ${video && nodi.length > 1 && !pannello ? `<button type="button" class="et-pillola et-sg-tasto sg-piu" data-sg="piu" id="sg-piu" aria-expanded="false" title="Scegli più nodi e falli seguire tutti insieme nel video">◌ <span>più nodi</span></button>` : ""}
                <button type="button" class="sg-chiudi" data-sg="chiudi" title="Chiudi senza salvare (Esc)">×</button>
            </div>
            ${video && nodi.length > 1 && !pannello ? `<div class="sg-nodi" id="sg-nodi" role="group" aria-label="Nodi da seguire insieme" hidden></div>` : ""}
            <div class="sg-corpo">
                <div class="sg-sinistra">
                    <div class="sg-palco" id="sg-palco">
                        <div class="sg-quadro" id="sg-quadro">
                            <img id="sg-foto" alt="" draggable="false">
                            <canvas id="sg-vista"></canvas>
                        </div>
                    </div>
                    ${video ? `<div class="sg-video" id="sg-video"${passaggio ? "" : " hidden"}>
                        <div class="sg-video-riga">
                            <button type="button" data-sg="prima" title="Fotogramma prima${tra("sagome.prima")}. Se l'hai guardato senza toccarlo, quello fatto dall'IA che lasci diventa Buona">◀</button>
                            <span class="sg-qui" id="sg-qui"></span>
                            <button type="button" data-sg="dopo" title="Fotogramma dopo${tra("sagome.dopo")}. Se l'hai guardato senza toccarlo, quello fatto dall'IA che lasci diventa Buona">▶</button>
                            <span class="sg-seguita tenue" id="sg-seguita"></span>
                            <span class="sg-spazio"></span>
                            <button type="button" data-sg="buona" id="sg-buona" title="Qui l'IA l'ha seguita bene: vale come esempio">Buona</button>
                            <button type="button" data-sg="non-buona" id="sg-non-buona" title="Qui l'IA ha sbagliato: non vale come esempio. Per correggerla, disegnala e salva">Non buona</button>
                            <button type="button" data-sg="non-ce" id="sg-non-ce" title="Qui la cosa non c'è${tra("sagome.non_ce")}: la sagoma sparisce e l'IA impara a non inventarla nei fotogrammi dopo">Non c'è</button>
                            ${pannello ? "" : seguiEControllo}
                        </div>
                        ${live === "movimento" ? `<div class="sg-live">
                            <button type="button" class="sg-la-foto" data-sg="alla-foto" title="Torna alla foto, a piena qualità">Foto</button>` : ""}
                        <div class="sg-striscia" id="sg-striscia" role="listbox" aria-label="Fotogrammi del video"></div>
                        ${live === "movimento" ? "</div>" : ""}
                        <div class="sg-video-riga" id="sg-riga-guarda" hidden>
                            <span class="sg-seguita" id="sg-da-guardare" role="status"></span>
                            <button type="button" data-sg="guarda" id="sg-guarda" title="Vai al prossimo fotogramma dove hai segnato «Non c'è» e l'IA vede l'altro uguale">Guarda</button>
                        </div>
                        <div class="sg-video-riga">
                            <button type="button" class="tasto-comando piccolo" data-sg="aggiungi" id="sg-aggiungi" title="Nel video c'è un'altra cosa uguale: disegnala qui e l'IA la segue in tutto il video, aggiungendola alle sagome che hai già">Aggiungi un altro uguale</button>
                            <span class="sg-spazio"></span>
                            <button type="button" class="tasto-comando piccolo" data-sg="finito" id="sg-finito" title="I fotogrammi preparati di questo video restano salvati finché non premi qui">Ho finito con questo video</button>
                        </div>
                        ${pannello ? `<div class="sg-segni" id="sg-segni" hidden></div>` : ""}
                        ${legenda}
                        <details class="sg-dettaglio" id="sg-dettaglio" hidden>
                            <summary>Dettagli del guasto</summary>
                            <pre class="sg-passi" id="sg-passi"></pre>
                            <p class="tenue">Non ci sono nomi di cartelle, di foto o di nodi: solo i pezzi del programma dove si è rotto.</p>
                            <button type="button" class="tasto-comando piccolo" data-sg="copia" id="sg-copia">Copia i dettagli tecnici</button>
                        </details>
                    </div>` : live === "foto" ? `<div class="sg-video" id="sg-live-foto">
                        <div class="sg-video-riga">
                            <button type="button" disabled title="Sei già all'inizio">◀</button>
                            <span class="sg-qui">Foto</span>
                            <button type="button" data-sg="al-movimento" data-fg="0" id="sg-al-movimento" title="Primo fotogramma del movimento${tra("sagome.dopo")}" disabled>▶</button>
                            <span class="sg-seguita tenue" id="sg-live-stato" role="status"></span>
                            <span class="sg-spazio"></span>
                            <button type="button" class="sg-posto" disabled aria-hidden="true">Non c'è</button>
                        </div>
                        <div class="sg-live">
                            <button type="button" class="sg-la-foto qui" aria-current="true" title="Sei sulla foto, a piena qualità">Foto</button>
                            <div class="sg-striscia" id="sg-live-striscia" aria-label="Fotogrammi del movimento"></div>
                        </div>
                        <div class="sg-video-riga sg-posto" aria-hidden="true"><button type="button" class="tasto-comando piccolo" disabled>Ho finito con questo video</button></div>
                        ${legenda}
                    </div>` : ""}
                </div>
                ${lato}
            </div>
        </div>`;
    document.body.appendChild(velo);
    const $ = (id) => velo.querySelector(`#${id}`);
    const immagine = $("sg-foto");
    const vista = $("sg-vista");
    const stato = $("sg-stato");

    const s = {
        strumento: "clic", raggio: 18, griglia: null, punti: [], sam: null, base: null,
        gesti: [], inCorso: null, samUsato: false, manoUsata: false, guardata: null,
        chiedendo: 0, vivo: true, basta: new AbortController(), cambiata: false, mostraBordo: true, inFila: new Map(), fermi: 0,
        video: null, fotogramma: -1, righe: [], seguita: null, giro: null, caricando: 0, aggiunta: null,
        multi: null, vuoti: new Map(), guardati: new Set(), proposta: null,
    };
    const vc = { acceso: false, pronti: new Map(), votati: new Map(), daButtare: [], mostrato: -1,
        mostratoDa: 0, caricaMs: CARICA_MS_DI_PARTENZA, passoMs: PASSO_MS_DI_PARTENZA, ultimoPasso: 0, verso: 1,
        basi: new Map(), striscia: "", vistoQui: -1, inUso: new Map(), buttati: new Set() };
    const sc = { verso: 0, inizio: 0, ultimo: 0, giro: 0, attesa: 0, tasto: false, tenuto: false, saltaClic: false,
        visti: [], daMandare: [], mandando: null, ogni: 0 };
    const lv = { quanti: 0, html: "", giro: 0, fine: 0, passando: false, pronto: passaggio ? passaggio.pronto : null,
        presi: passaggio ? passaggio.presi : new Map(), laFoto: passaggio ? passaggio.laFoto : null, prima: null };
    const parole = new Map();
    const pr = { segni: [], trascina: null, no: null, proposti: [...proposti], caricando: 0 };
    const sp = { da: null, voci: [], scelto: null, errore: "", lavoro: false, giro: 0, attesa: 0 };
    if (pannello) {
        if (!nodi.some((x) => x.nodo === nodo)) nodi = [{ nodo, nome }, ...nodi];
        s.multi = {
            scelti: nodi.map((x) => x.nodo), colori: new Map(nodi.map((x, i) => [x.nodo, i])),
            stati: new Map(), righe: new Map(), seguite: new Map(), insieme: null, figure: new Map(),
        };
        nodi.forEach((x) => { if (!MODI_RICORDATI.has(x.nodo)) MODI_RICORDATI.set(x.nodo, x.idea ? "parole" : "sagoma"); });
        if (!video) {
            s.fotogramma = -1;
            s.righe = righeDi(nodo);
        }
    }

    const scrivi = (testo, male = false) => {
        stato.textContent = testo || "";
        stato.classList.toggle("male", !!male);
    };

    async function chiudi(tieni = false) {
        if (!s.vivo) return;
        if (s.cambiata || s.salvando) {
            try { await inFila(() => salvaDaSolo()); } catch { return; }
        }
        if (!s.vivo) return;
        s.vivo = false;
        s.basta.abort();
        clearTimeout(s.giro);
        clearTimeout(sc.attesa);
        fermaLoScorrere();
        tieniSolo([]);
        window.removeEventListener("resize", ridisegna);
        document.removeEventListener("keydown", tasti, true);
        document.removeEventListener("keyup", tastoLasciato, true);
        window.removeEventListener("blur", lasciaTutto);
        clearTimeout(lv.giro);
        if (tieni !== true) velo.remove();
    }

    async function passaDiLa(fotogramma) {
        if (!quandoLive || lv.passando || !s.vivo) return;
        lv.passando = true;
        await chiudi(true);
        if (s.vivo) { lv.passando = false; return; }
        const quadro = lv.prima && vc.mostrato < 0 && live === "movimento" ? lv.prima.firstElementChild : $("sg-quadro");
        const palco = $("sg-palco").getBoundingClientRect();
        const q = quadro.getBoundingClientRect();
        const dati = {
            quadro, dove: { x: q.left - palco.left, y: q.top - palco.top },
            pronto: live === "foto" ? lv.pronto : { ...lv.pronto, ...s.video, stato: "pronto" },
            striscia: $(live === "foto" ? "sg-live-striscia" : "sg-striscia").innerHTML,
            presi: lv.presi, laFoto: live === "foto" ? immagine : lv.laFoto,
        };
        try { quandoLive({ nodo, fotogramma, passaggio: dati }); } finally { velo.remove(); }
    }

    function tieniQuellaDiPrima() {
        const { quadro, dove } = passaggio;
        const palco = $("sg-palco");
        const sopra = document.createElement("div");
        sopra.className = "sg-prima";
        sopra.setAttribute("aria-hidden", "true");
        Object.assign(sopra.style, {
            left: `${palco.offsetLeft}px`, top: `${palco.offsetTop}px`,
            width: `${palco.offsetWidth}px`, height: `${palco.offsetHeight}px`,
        });
        [quadro, ...quadro.querySelectorAll("[id]")].forEach((x) => x.removeAttribute("id"));
        Object.assign(quadro.style, { left: `${dove.x}px`, top: `${dove.y}px` });
        sopra.append(quadro);
        palco.after(sopra);
        lv.prima = sopra;
    }

    function sfumaQuellaDiPrima() {
        const sopra = lv.prima;
        if (!sopra) return;
        lv.prima = null;
        const togli = () => sopra.remove();
        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { togli(); return; }
        const stile = getComputedStyle(sopra);
        sopra.animate([{ opacity: 1 }, { opacity: 0 }], {
            duration: parseFloat(stile.getPropertyValue("--gesto")) || 180,
            easing: stile.getPropertyValue("--uscita").trim() || "ease-out", fill: "forwards",
        }).finished.then(togli, togli);
    }

    function prendiIlFotogramma(f) {
        if (live !== "foto" || !lv.pronto || !s.vivo) return;
        const indirizzo = indirizzoDelFotogramma(movimento, lv.pronto, f);
        if (lv.presi.has(indirizzo)) return;
        lv.presi.clear();
        const preso = scarica(indirizzo);
        preso.catch(() => { if (lv.presi.get(indirizzo) === preso) lv.presi.delete(indirizzo); });
        lv.presi.set(indirizzo, preso);
    }

    function scarica(indirizzo, altro = {}) {
        return fetch(indirizzo, altro).then((risposta) => {
            if (!risposta.ok) throw new Error("precarica");
            return risposta.blob();
        });
    }

    function disegnaLaLive(righe, assenti) {
        const per = new Map(righe.map((riga) => [riga.fotogramma, riga]));
        const vuoti = new Set(assenti);
        const html = Array.from({ length: lv.quanti }, (_, i) => {
            const riga = per.get(i);
            const quale = !riga ? (vuoti.has(i) ? "assente" : "vuota") : riga.come !== "seguita" ? "utente"
                : !riga.buona ? "nonbuona" : riga.da_controllare ? "dubbia" : "sicura";
            return `<button type="button" class="sg-fg ${quale}" data-sg="al-movimento" data-fg="${i}" title="Fotogramma ${i + 1} del movimento${NOMI[quale] ? ": " + NOMI[quale] : ""}"></button>`;
        }).join("");
        if (html === lv.html) return;
        lv.html = html;
        $("sg-live-striscia").innerHTML = html;
        $("sg-live-striscia").inert = false;
    }

    async function guardaLaLive(ancora = 0) {
        if (live !== "foto" || !movimento || !lv.quanti || !s.vivo) return;
        clearTimeout(lv.giro);
        const chi = nodo;
        const fine = Math.max(lv.fine, performance.now() + ancora);
        lv.fine = fine;
        let segue = false;
        try {
            const dati = await chiedi(`/api/sagome/video/${movimento}/${chi}`);
            if (!s.vivo || chi !== nodo) return;
            segue = STATI_IN_CORSO.includes((dati.seguita || {}).stato);
            disegnaLaLive(dati.fotogrammi, dati.assenti || []);
            $("sg-live-stato").textContent = segue ? "La porto nel movimento…" : dati.avviso || "";
        } catch (errore) {
            if (s.vivo) $("sg-live-stato").textContent = errore.message;
            return;
        }
        if (segue || performance.now() < fine) lv.giro = setTimeout(guardaLaLive, OGNI_QUANTO);
    }

    async function preparaLaLive() {
        if (live !== "foto" || !movimento || !s.vivo) return;
        const dove = $("sg-live-stato");
        try {
            let dati = await chiedi(`/api/sagome/video/${movimento}/prepara`, { method: "POST" });
            while (s.vivo && dati.stato === "in_preparazione") {
                dove.textContent = dati.attesi ? `Preparo il movimento… ${dati.preparati} di ${dati.attesi}` : "Preparo il movimento…";
                await new Promise((fatto) => setTimeout(fatto, OGNI_QUANTO));
                dati = await chiedi(`/api/sagome/video/${movimento}/pronto`);
            }
            if (!s.vivo) return;
            if (dati.stato !== "pronto") { dove.textContent = dati.guasto || "Il movimento non si è preparato."; return; }
            lv.quanti = dati.quanti;
            lv.pronto = { ...dati, istanti: dati.istanti || [], inizio: dati.inizio || 0 };
            dove.textContent = "";
            $("sg-al-movimento").disabled = false;
            if (!lv.html && !passaggio) disegnaLaLive([], []);
            prendiIlFotogramma(0);
            await guardaLaLive();
        } catch (errore) {
            if (s.vivo) dove.textContent = errore.message;
        }
    }

    function scegliStrumento(chi) {
        s.strumento = chi;
        velo.querySelectorAll("[data-strumento]").forEach((b) => b.classList.toggle("acceso", b.dataset.strumento === chi));
        vista.dataset.strumento = chi;
        $("sg-aiuto").textContent = (STRUMENTI.find((x) => x[0] === chi) || [])[3] || "";
    }

    function maschera(q = s) {
        const [larga, alta] = s.griglia;
        const c = tela(larga, alta);
        const g = c.getContext("2d");
        g.imageSmoothingEnabled = false;
        if (q.base) g.drawImage(q.base.img, q.base.x, q.base.y, q.base.w, q.base.h);
        if (q.sam) g.drawImage(q.sam.img, q.sam.x, q.sam.y, q.sam.w, q.sam.h);
        q.gesti.forEach((gesto) => { if (gesto.tipo === "pezzo" && gesto.sam) g.drawImage(gesto.sam.img, gesto.sam.x, gesto.sam.y, gesto.sam.w, gesto.sam.h); });
        const tutti = q.inCorso ? [...q.gesti, q.inCorso] : q.gesti;
        tutti.forEach((gesto) => disegnaGesto(g, gesto, larga, alta));
        return c;
    }

    function disegnaGesto(g, gesto, larga, alta) {
        if (gesto.tipo === "punto" || gesto.tipo === "pezzo") return;
        g.save();
        g.globalCompositeOperation = gesto.togli ? "destination-out" : "source-over";
        g.fillStyle = g.strokeStyle = tono("--su-foto");
        const p = gesto.punti.map(([x, y]) => [x * larga, y * alta]);
        if (gesto.tipo === "contorno") {
            if (p.length < 3) { g.restore(); return; }
            g.beginPath();
            g.moveTo(p[0][0], p[0][1]);
            p.slice(1).forEach(([x, y]) => g.lineTo(x, y));
            g.closePath();
            g.fill();
            g.restore();
            return;
        }
        const r = gesto.raggio * larga;
        g.lineCap = g.lineJoin = "round";
        g.lineWidth = r * 2;
        g.beginPath();
        g.moveTo(p[0][0], p[0][1]);
        if (p.length === 1) g.lineTo(p[0][0] + 0.01, p[0][1]);
        p.slice(1).forEach(([x, y]) => g.lineTo(x, y));
        g.stroke();
        g.restore();
    }

    const tele = new Map();
    let strato = null;
    let ferma = null;

    function riusa(nome, larga, alta) {
        let c = tele.get(nome);
        if (!c) {
            c = tela(larga, alta);
            tele.set(nome, c);
        } else if (c.width !== larga || c.height !== alta) {
            c.width = larga;
            c.height = alta;
        } else {
            const g = c.getContext("2d");
            g.globalCompositeOperation = "source-over";
            g.clearRect(0, 0, larga, alta);
        }
        return c;
    }

    function mascheraFerma() {
        const firma = [s.griglia[0], s.griglia[1], s.base, s.sam, ...s.gesti];
        if (ferma && ferma.firma.length === firma.length && ferma.firma.every((v, i) => v === firma[i])) return ferma.m;
        ferma = { firma, m: maschera({ base: s.base, sam: s.sam, gesti: s.gesti, inCorso: null }) };
        return ferma.m;
    }

    function mascheraDaVedere() {
        const fondo = mascheraFerma();
        if (!s.inCorso) return fondo;
        const [larga, alta] = s.griglia;
        const m = riusa("lavoro", larga, alta);
        const g = m.getContext("2d");
        g.imageSmoothingEnabled = false;
        g.drawImage(fondo, 0, 0);
        disegnaGesto(g, s.inCorso, larga, alta);
        return m;
    }

    function visibile() {
        const tutta = { x: 0, y: 0, w: vista.width, h: vista.height };
        if (VISTA.zoom <= 1) return tutta;
        const v = vista.getBoundingClientRect();
        const p = $("sg-palco").getBoundingClientRect();
        if (!v.width || !v.height) return tutta;
        const k = vista.width / v.width;
        const margine = 32;
        const x0 = Math.max(0, Math.floor((Math.max(v.left, p.left) - v.left - margine) * k));
        const y0 = Math.max(0, Math.floor((Math.max(v.top, p.top) - v.top - margine) * k));
        const x1 = Math.min(vista.width, Math.ceil((Math.min(v.right, p.right) - v.left + margine) * k));
        const y1 = Math.min(vista.height, Math.ceil((Math.min(v.bottom, p.bottom) - v.top + margine) * k));
        return { x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0) };
    }

    function colora(nome, m, zona, pieno, bordo, passo) {
        const scalata = riusa(`${nome}-scalata`, zona.w, zona.h);
        const sc = scalata.getContext("2d");
        sc.imageSmoothingEnabled = true;
        sc.drawImage(m, -zona.x, -zona.y, vista.width, vista.height);
        const tinta = riusa(`${nome}-tinta`, zona.w, zona.h);
        const t = tinta.getContext("2d");
        t.drawImage(scalata, 0, 0);
        t.globalCompositeOperation = "source-in";
        t.fillStyle = pieno;
        t.fillRect(0, 0, zona.w, zona.h);
        if (!s.mostraBordo) return { tinta, fascia: null };
        const fascia = riusa(`${nome}-bordo`, zona.w, zona.h);
        const b = fascia.getContext("2d");
        [[passo, 0], [-passo, 0], [0, passo], [0, -passo]].forEach(([dx, dy]) => b.drawImage(scalata, dx, dy));
        b.globalCompositeOperation = "destination-out";
        b.drawImage(scalata, 0, 0);
        b.globalCompositeOperation = "source-in";
        b.fillStyle = bordo;
        b.fillRect(0, 0, zona.w, zona.h);
        return { tinta, fascia };
    }

    function ridisegna() {
        if (!s.vivo || !s.griglia) return;
        strato = null;
        if (impagina()) dipingi();
    }

    function impagina() {
        const quadro = $("sg-quadro");
        const palco = $("sg-palco");
        const spazio = [palco.clientWidth - 24, palco.clientHeight - 24];
        const naturale = s.video && s.video.larghezza && s.video.altezza ? [s.video.larghezza, s.video.altezza]
            : [immagine.naturalWidth || 1, immagine.naturalHeight || 1];
        const intera = Math.max(0.01, Math.min(spazio[0] / naturale[0], spazio[1] / naturale[1]));
        const dpr = window.devicePixelRatio || 1;
        const tetto = Math.sqrt(PUNTI_MASSIMI / (naturale[0] * naturale[1] * intera * intera * dpr * dpr));
        const zoom = Math.max(1, Math.min(VISTA.zoom, ZOOM_MASSIMO, tetto));
        if (VISTA.zoom > zoom) VISTA.zoom = zoom;
        if (zoom <= 1) { VISTA.cx = 0.5; VISTA.cy = 0.5; }
        const adatta = intera * zoom;
        palco.classList.toggle("ingrandito", zoom > 1);
        immagine.style.width = `${Math.floor(naturale[0] * adatta)}px`;
        immagine.style.height = `${Math.floor(naturale[1] * adatta)}px`;
        const larga = immagine.clientWidth;
        const alta = immagine.clientHeight;
        if (!larga || !alta) return false;
        const scala = window.devicePixelRatio || 1;
        const w = Math.round(larga * scala);
        const h = Math.round(alta * scala);
        if (vista.width !== w) vista.width = w;
        if (vista.height !== h) vista.height = h;
        vista.style.width = `${larga}px`;
        vista.style.height = `${alta}px`;
        quadro.style.setProperty("--sg-larga", `${larga}px`);
        if (zoom > 1) {
            const q = quadro.getBoundingClientRect();
            const p = palco.getBoundingClientRect();
            palco.scrollLeft = q.left - p.left + palco.scrollLeft + VISTA.cx * larga - palco.clientWidth / 2;
            palco.scrollTop = q.top - p.top + palco.scrollTop + VISTA.cy * alta - palco.clientHeight / 2;
        }
        return true;
    }

    function dipingi() {
        const g = vista.getContext("2d");
        g.clearRect(0, 0, vista.width, vista.height);
        const zona = visibile();
        if (!zona.w || !zona.h) return;
        const scala = window.devicePixelRatio || 1;
        const chiave = [vista.width, vista.height, zona.x, zona.y, zona.w, zona.h, s.fotogramma, s.mostraBordo].join();
        if (!(s.inCorso && strato && strato.inCorso === s.inCorso && strato.chiave === chiave)) {
            if (s.multi) segnaLInsieme();
            const altri = riusa("altri", zona.w, zona.h);
            if (insieme()) disegnaGliAltri(altri.getContext("2d"), scala, zona);
            strato = { inCorso: s.inCorso, chiave, altri };
        }
        g.drawImage(strato.altri, zona.x, zona.y);
        const { tinta, fascia } = colora("questa", mascheraDaVedere(), zona, COLORE(tintaDi(nodo)), BORDO(tintaDi(nodo)), Math.max(1, Math.round(1.5 * scala)));
        if (fascia) g.drawImage(fascia, zona.x, zona.y);
        g.drawImage(tinta, zona.x, zona.y);
        s.punti.forEach((punto) => {
            g.beginPath();
            g.arc(punto.x * vista.width, punto.y * vista.height, 6 * scala, 0, Math.PI * 2);
            g.fillStyle = punto.dentro ? tono("--bene") : tono("--male");
            g.fill();
            g.lineWidth = 2 * scala;
            g.strokeStyle = tono("--su-foto");
            g.stroke();
        });
        if (s.inCorso && s.inCorso.tipo === "contorno") {
            g.save();
            g.beginPath();
            s.inCorso.punti.forEach(([x, y], i) => (i ? g.lineTo : g.moveTo).call(g, x * vista.width, y * vista.height));
            g.setLineDash([6 * scala, 4 * scala]);
            g.lineWidth = 1.5 * scala;
            g.strokeStyle = tono("--su-foto");
            g.stroke();
            g.restore();
        }
    }

    function dove(evento) {
        const r = vista.getBoundingClientRect();
        return [Math.min(1, Math.max(0, (evento.clientX - r.left) / r.width)),
                Math.min(1, Math.max(0, (evento.clientY - r.top) / r.height))];
    }

    function chiediASam() {
        const lavoro = samDavvero();
        s.samInCorso = lavoro;
        lavoro.finally(() => { if (s.samInCorso === lavoro) s.samInCorso = null; });
        return lavoro;
    }

    async function samDavvero() {
        const numero = ++s.chiedendo;
        if (!s.punti.length) { s.sam = null; ridisegna(); return; }
        scrivi("SAM sta guardando…");
        try {
            const dati = s.video
                ? await chiedi(`/api/sagome/video/${foto}/scegli`, { ...json({ punti: s.punti, fotogramma: s.fotogramma }), signal: s.basta.signal })
                : await chiedi(`/api/sagome/${foto}/scegli`, { ...json({ punti: s.punti }), signal: s.basta.signal });
            if (numero !== s.chiedendo || !s.vivo) return;
            if (dati.vuota) {
                s.sam = null;
                scrivi(dati.messaggio, true);
            } else {
                const img = soloIlBianco(await carica(`data:image/png;base64,${dati.png}`));
                if (numero !== s.chiedendo || !s.vivo) return;
                const [larga, alta] = s.griglia;
                const kx = larga / dati.larghezza;
                const ky = alta / dati.altezza;
                s.sam = { img, x: dati.x * kx, y: dati.y * ky, w: dati.larga * kx, h: dati.alta * ky };
                s.samUsato = true;
                scrivi(dati.dove === "processore" ? "Fatto (col processore: la scheda era occupata)." : "Fatto. Correggi con altri clic, col pennello o col contorno; Shift+clic per un altro pezzo staccato.");
            }
            s.cambiata = true;
            ridisegna();
        } catch (errore) {
            if (numero !== s.chiedendo || !s.vivo) return;
            s.punti.pop();
            s.gesti = s.gesti.filter((gesto, i) => !(gesto.tipo === "punto" && i === s.gesti.length - 1));
            scrivi(`${errore.message} Puoi sempre disegnarla a mano col pennello o col contorno.`, true);
            ridisegna();
        }
    }

    async function guarda() {
        if (s.guardata) return s.guardata;
        s.guardata = chiedi(`/api/sagome/${foto}/guarda`, { method: "POST", signal: s.basta.signal }).catch((errore) => {
            s.guardata = null;
            throw errore;
        });
        return s.guardata;
    }

    vista.addEventListener("contextmenu", (evento) => evento.preventDefault());
    const palcoQui = $("sg-palco");
    function centroDaQui() {
        const q = $("sg-quadro").getBoundingClientRect();
        const p = palcoQui.getBoundingClientRect();
        if (!q.width || !q.height) return;
        VISTA.cx = Math.min(1, Math.max(0, (p.left + palcoQui.clientWidth / 2 - q.left) / q.width));
        VISTA.cy = Math.min(1, Math.max(0, (p.top + palcoQui.clientHeight / 2 - q.top) / q.height));
    }
    palcoQui.addEventListener("wheel", (evento) => {
        if (!s.griglia) return;
        evento.preventDefault();
        const q = $("sg-quadro").getBoundingClientRect();
        if (!q.width || !q.height) return;
        const px = Math.min(1, Math.max(0, (evento.clientX - q.left) / q.width));
        const py = Math.min(1, Math.max(0, (evento.clientY - q.top) / q.height));
        const passo = evento.deltaMode === 1 ? evento.deltaY * 16 : evento.deltaY;
        VISTA.zoom = Math.max(1, Math.min(ZOOM_MASSIMO, VISTA.zoom * Math.exp(-passo * 0.0015)));
        VISTA.cx = px;
        VISTA.cy = py;
        ridisegna();
        const q2 = $("sg-quadro").getBoundingClientRect();
        palcoQui.scrollLeft += q2.left + px * q2.width - evento.clientX;
        palcoQui.scrollTop += q2.top + py * q2.height - evento.clientY;
        centroDaQui();
    }, { passive: false });
    let trascinaVista = null;
    palcoQui.addEventListener("pointerdown", (evento) => {
        if (evento.button !== 1 || VISTA.zoom <= 1) return;
        evento.preventDefault();
        trascinaVista = { x: evento.clientX, y: evento.clientY, l: palcoQui.scrollLeft, t: palcoQui.scrollTop };
        palcoQui.setPointerCapture(evento.pointerId);
    });
    palcoQui.addEventListener("pointermove", (evento) => {
        if (!trascinaVista) return;
        palcoQui.scrollLeft = trascinaVista.l - (evento.clientX - trascinaVista.x);
        palcoQui.scrollTop = trascinaVista.t - (evento.clientY - trascinaVista.y);
        centroDaQui();
    });
    const lasciaVista = () => { trascinaVista = null; };
    palcoQui.addEventListener("pointerup", lasciaVista);
    palcoQui.addEventListener("pointercancel", lasciaVista);
    let daScorrere = 0;
    palcoQui.addEventListener("scroll", () => {
        if (VISTA.zoom <= 1 || daScorrere) return;
        daScorrere = requestAnimationFrame(() => { daScorrere = 0; if (s.vivo && s.griglia) dipingi(); });
    }, { passive: true });
    vista.addEventListener("pointerdown", (evento) => {
        if (!s.griglia || ![0, 2, 5].includes(evento.button) || !siDisegnaQui()) return;
        evento.preventDefault();
        if (salvoQui()) { scrivi("Salvo la sagoma di prima, un attimo…"); return; }
        const [x, y] = dove(evento);
        const togli = evento.altKey || evento.button === 2 || evento.button === 5;
        if (s.strumento === "clic") {
            if (evento.shiftKey && !togli && s.punti.length) {
                s.gesti.push({ tipo: "pezzo", punti: s.punti, sam: s.sam });
                s.punti = [];
                s.sam = null;
                s.chiedendo += 1;
            }
            s.punti.push({ x, y, dentro: !togli });
            s.gesti.push({ tipo: "punto" });
            s.cambiata = true;
            (s.video ? Promise.resolve() : guarda()).then(chiediASam, (errore) => {
                s.punti.pop();
                s.gesti.pop();
                scrivi(`${errore.message} Intanto puoi disegnarla a mano col pennello o col contorno.`, true);
                ridisegna();
            });
            ridisegna();
            return;
        }
        vista.setPointerCapture(evento.pointerId);
        const larga = vista.getBoundingClientRect().width;
        s.inCorso = {
            tipo: s.strumento === "contorno" ? "contorno" : "pennello",
            togli: s.strumento === "gomma" || togli,
            raggio: s.raggio / larga,
            punti: [[x, y]],
        };
        ridisegna();
    });
    let daRidisegnare = 0;
    vista.addEventListener("pointermove", (evento) => {
        if (!s.inCorso) return;
        s.inCorso.punti.push(dove(evento));
        if (!daRidisegnare) daRidisegnare = requestAnimationFrame(() => { daRidisegnare = 0; if (s.vivo && s.griglia) dipingi(); });
    });
    const finisci = () => {
        cancelAnimationFrame(daRidisegnare);
        daRidisegnare = 0;
        if (!s.inCorso) return;
        s.gesti.push(s.inCorso);
        s.inCorso = null;
        s.manoUsata = true;
        s.cambiata = true;
        ridisegna();
    };
    vista.addEventListener("pointerup", finisci);
    vista.addEventListener("pointercancel", finisci);

    function annulla() {
        const ultimo = s.gesti.pop();
        if (!ultimo) return;
        if (ultimo.tipo === "pezzo") {
            s.punti = ultimo.punti;
            s.sam = ultimo.sam;
            s.chiedendo += 1;
        }
        if (ultimo.tipo === "punto") {
            s.punti.pop();
            if (s.punti.length || !s.gesti.some((gesto) => gesto.tipo === "pezzo")) chiediASam();
            else {
                const pezzo = [...s.gesti].reverse().find((gesto) => gesto.tipo === "pezzo");
                s.gesti.splice(s.gesti.lastIndexOf(pezzo), 1);
                s.punti = pezzo.punti;
                s.sam = pezzo.sam;
                s.chiedendo += 1;
            }
        }
        s.cambiata = true;
        ridisegna();
    }

    function pulisci() {
        s.punti = [];
        s.gesti = [];
        s.sam = null;
        s.base = null;
        s.chiedendo += 1;
        s.cambiata = true;
        scrivi("");
        ridisegna();
    }

    function come(q = s) {
        const daSam = !!q.sam || q.gesti.some((gesto) => gesto.tipo === "pezzo" && gesto.sam) || (q.base && q.base.come !== "mano");
        const aMano = q.gesti.some((gesto) => gesto.tipo !== "punto" && gesto.tipo !== "pezzo") || (q.base && q.base.come !== "clic");
        if (daSam && aMano) return "misto";
        return daSam ? "clic" : "mano";
    }

    function ritaglio(q = s) {
        const m = maschera(q);
        const [larga, alta] = s.griglia;
        const pixel = m.getContext("2d").getImageData(0, 0, larga, alta).data;
        let x0 = larga, y0 = alta, x1 = -1, y1 = -1;
        for (let y = 0; y < alta; y += 1) {
            const riga = y * larga * 4;
            for (let x = 0; x < larga; x += 1) {
                if (pixel[riga + x * 4 + 3] > 127) {
                    if (x < x0) x0 = x;
                    if (x > x1) x1 = x;
                    if (y < y0) y0 = y;
                    if (y > y1) y1 = y;
                }
            }
        }
        if (x1 < 0) return null;
        const w = x1 - x0 + 1;
        const h = y1 - y0 + 1;
        const pezzo = tela(w, h);
        const g = pezzo.getContext("2d");
        const dentro = g.createImageData(w, h);
        for (let y = 0; y < h; y += 1) {
            for (let x = 0; x < w; x += 1) {
                const pieno = pixel[((y + y0) * larga + x + x0) * 4 + 3] > 127 ? 255 : 0;
                const i = (y * w + x) * 4;
                dentro.data[i] = dentro.data[i + 1] = dentro.data[i + 2] = pieno;
                dentro.data[i + 3] = 255;
            }
        }
        g.putImageData(dentro, 0, 0);
        return { x: x0, y: y0, larga: w, alta: h, png: pezzo.toDataURL("image/png").split(",")[1] };
    }

    async function aspettaSam() {
        while (s.samInCorso) {
            scrivi("Aspetto SAM, poi salvo…");
            await s.samInCorso.catch(() => null);
        }
    }

    async function salvaDaSolo() {
        if (s.aggiunta || !s.cambiata || !s.griglia || !siDisegnaQui() || insiemeInCorso()) return;
        await aspettaSam();
        if (!s.vivo) return;
        const pezzo = ritaglio();
        s.cambiata = false;
        if (!pezzo) return;
        const [larghezza, altezza] = s.griglia;
        try {
            const dati = await chiedi("/api/sagome/salva", json({
                scatto_id: scatto, file_id: foto, nodo_id: nodo, come: come(),
                larghezza, altezza, ...pezzo, ...(s.video ? { fotogramma: s.fotogramma } : {}),
                ...(insieme() ? { segui: false } : {}),
            }));
            if (quandoCambia) quandoCambia(dati.sagome);
            if (dati.seguita) s.seguita = dati.seguita;
            if (s.vivo) scrivi(`Salvata da sola la sagoma di ${nome}.`);
            if (s.video && s.vivo) await aggiorna();
        } catch (errore) {
            s.cambiata = true;
            if (s.vivo) scrivi(`Non sono riuscito a salvarla da solo: ${errore.message}`, true);
            throw errore;
        }
    }

    async function salva() {
        if (s.aggiunta) { await salvaLAggiunta(); return; }
        if (!siDisegnaQui()) return;
        await aspettaSam();
        if (!s.vivo) return;
        const pezzo = ritaglio();
        if (!pezzo) { scrivi("La sagoma è vuota: clicca sulla cosa o disegnala, poi salva.", true); return; }
        const [larghezza, altezza] = s.griglia;
        scrivi("Salvo…");
        try {
            const dati = await chiedi("/api/sagome/salva", json({
                scatto_id: scatto, file_id: foto, nodo_id: nodo, come: come(),
                larghezza, altezza, ...pezzo, ...(s.video ? { fotogramma: s.fotogramma } : {}),
                ...(insieme() ? { segui: false } : {}),
            }));
            s.cambiata = false;
            if (quandoCambia) quandoCambia(dati.sagome);
            if (!s.video && pannello) { rileggiLaFoto("Salvata."); guardaLaLive(ASPETTA_LA_LIVE_MS); return; }
            if (!s.video) { chiudi(); return; }
            scrivi(insieme() ? `Salvata la sagoma di ${nome}. Premi «Segui» per farla seguire, oppure disegna gli altri nodi.`
                : "Salvata. L'IA la segue nel resto del video: guarda la striscia sotto.");
            if (dati.seguita) s.seguita = dati.seguita;
            await aggiorna();
            vaiA(s.fotogramma);
        } catch (errore) {
            scrivi(errore.message, true);
        }
    }

    async function togliLaSagoma() {
        const quale = s.video ? rigaQui() : sagoma;
        if (!quale) return;
        s.cambiata = false;
        try {
            const dati = await chiedi(`/api/sagome/${quale.id}/togli`, { method: "POST" });
            s.tolta = true;
            if (quandoCambia) quandoCambia(dati.sagome);
            if (!s.video && pannello) { rileggiLaFoto("Tolta. L'etichetta resta."); return; }
            if (!s.video) { chiudi(); return; }
            scrivi("Tolta. Le altre sagome di questo video restano.");
            await aggiorna();
            vaiA(s.fotogramma);
        } catch (errore) {
            scrivi(errore.message, true);
        }
    }

    async function togliTutte(tasto) {
        if (s.domanda) return;
        s.domanda = true;
        tasto.disabled = true;
        try {
            await (s.salvando || Promise.resolve()).catch(() => null);
            const { quante } = await chiedi(`/api/sagome/scatto/${scatto}`);
            if (!s.vivo) return;
            if (!quante) { scrivi("In questo scatto non ci sono sagome salvate."); return; }
            const quale = live ? "di questa foto live" : video ? "di questo video" : "di questa foto";
            const si = await chiediSeSi({
                titolo: `Togliere tutte le sagome ${quale}?`,
                sotto: `${quante === 1 ? "È una sola" : `Sono ${quante}`}, contando tutti i nodi, gli oggetti${video || live ? ", i fotogrammi" : ""} e quelle fatte dall'IA. Non si può annullare. Restano ${video && !live ? "il video" : "la foto"}, le etichette e i segni «non c'è».`,
                tasto: quante === 1 ? "Sì, toglila" : "Sì, toglile tutte", pericolo: true,
            });
            if (!si || !s.vivo) return;
            if (s.aggiunta) lasciaLAggiunta("");
            s.cambiata = false;
            scrivi("Tolgo le sagome…");
            const dati = await inFila(() => chiedi(`/api/sagome/scatto/${scatto}/togli-tutte`, { method: "POST" }));
            if (quandoCambia) quandoCambia(dati.sagome);
            if (!s.vivo) return;
            s.cambiata = false;
            s.tolta = true;
            vc.votati.clear();
            if (s.multi) { s.multi.stati.clear(); s.multi.righe.clear(); s.multi.seguite.clear(); s.multi.figure.clear(); }
            const fatto = `${dati.tolte === 1 ? "Tolta una sagoma" : `Tolte ${dati.tolte} sagome`}. Le etichette restano.`;
            if (s.video) {
                await aggiorna();
                if (!s.vivo) return;
                vaiA(s.fotogramma);
                scrivi(fatto);
            } else {
                rileggiLaFoto(fatto);
                guardaLaLive();
            }
        } catch (errore) {
            if (s.vivo) scrivi(errore.message, true);
        } finally {
            s.domanda = false;
            tasto.disabled = false;
        }
    }

    velo.addEventListener("click", (evento) => {
        const b = evento.target.closest("[data-sg],[data-strumento],[data-fg]");
        if (!b) { if (evento.target === velo) chiudi(); return; }
        if (cliccaSuiNodi(b)) return;
        if (b.dataset.strumento) scegliStrumento(b.dataset.strumento);
        else if (b.dataset.sg === "chiudi") chiudi();
        else if (b.dataset.sg === "alla-foto") passaDiLa(null);
        else if (b.dataset.sg === "al-movimento") passaDiLa(Number(b.dataset.fg));
        else if (b.dataset.sg === "annulla") annulla();
        else if (b.dataset.sg === "pulisci") pulisci();
        else if (b.dataset.sg === "salva") salva();
        else if (b.dataset.sg === "togli") togliLaSagoma();
        else if (b.dataset.sg === "togli-tutte") togliTutte(b);
        else if (b.dataset.sg === "prima" || b.dataset.sg === "dopo") {
            if (sc.saltaClic) { sc.saltaClic = false; return; }
            passa(b.dataset.sg === "prima" ? -1 : 1);
        }
        else if (b.dataset.sg === "buona") segnaBuona(true);
        else if (b.dataset.sg === "non-buona") segnaBuona(false);
        else if (b.dataset.sg === "non-ce") nonCe();
        else if (b.dataset.sg === "segui") seguiDiNuovo();
        else if (b.dataset.sg === "segui-tutto") seguiDiNuovo(true);
        else if (b.dataset.sg === "veloce") accendiIlControllo(!vc.acceso);
        else if (b.dataset.sg === "copia") copiaIDettagli();
        else if (b.dataset.sg === "finito") hoFinito(b);
        else if (b.dataset.sg === "aggiungi") aggiungiUnAltro();
        else if (b.dataset.sg === "guarda") guardaIlProssimo();
        else if (b.dataset.sg === "rispondi") rispondiAParole(b);
        else if (b.dataset.sg === "di-no") chiediIlPercheNo(b.dataset.sgNodo);
        else if (b.dataset.sg === "proposto") rispondiAlProposto(b);
        else if (b.dataset.sg === "segno") vaiA(Number(b.dataset.fg));
        else if (b.dataset.fg !== undefined && !b.classList.contains("segno")) vaiA(Number(b.dataset.fg));
    });
    const tasti = (evento) => {
        if (!s.vivo || s.domanda) return;
        evento.stopPropagation();
        if (evento.key === "Escape") { evento.preventDefault(); if (s.aggiunta) lasciaLAggiunta("Aggiunta annullata."); else if (sp.da !== null) chiudiLoSpostamento(); else chiudi(); return; }
        if (tastoDi(evento, "sagome.annulla")) { evento.preventDefault(); annulla(); return; }
        if (evento.target.tagName === "INPUT" && evento.target.type !== "range") return;
        if (tastoVeloce(evento)) return;
        if (tastoDi(evento, "sagome.salva")) { evento.preventDefault(); salva(); return; }
        if (s.video && tastoDi(evento, "sagome.non_ce")) { evento.preventDefault(); if (!evento.repeat) nonCe(); return; }
        const verso = tastoDi(evento, "sagome.dopo") ? 1 : tastoDi(evento, "sagome.prima") ? -1 : 0;
        if (live === "foto" && verso) {
            evento.preventDefault();
            if (verso > 0 && !evento.repeat && lv.quanti) passaDiLa(0);
            return;
        }
        if (s.video && verso) {
            evento.preventDefault();
            if (evento.repeat) { if (!sc.verso) cominciaAScorrere(verso, true); return; }
            if (!passa(verso)) return;
            clearTimeout(sc.attesa);
            sc.tenuto = true;
            sc.attesa = setTimeout(() => { if (sc.tenuto) cominciaAScorrere(verso, true); }, TENUTO_MS);
            return;
        }
        const pennello = tastoDi(evento, "sagome.pennello_piu") ? 4 : tastoDi(evento, "sagome.pennello_meno") ? -4 : 0;
        if (pennello) {
            evento.preventDefault();
            s.raggio = Math.max(2, Math.min(120, s.raggio + pennello));
            $("sg-raggio").value = s.raggio;
            $("sg-raggio-n").textContent = s.raggio;
            return;
        }
        const scelto = STRUMENTI.find((x) => tastoDi(evento, x[2]));
        if (scelto) { evento.preventDefault(); scegliStrumento(scelto[0]); }
    };
    document.addEventListener("keydown", tasti, true);
    const tastoLasciato = (evento) => {
        if (tastoDi(evento, "sagome.dopo") || tastoDi(evento, "sagome.prima")) { sc.tenuto = false; clearTimeout(sc.attesa); }
        if (sc.tasto && (tastoDi(evento, "sagome.dopo") || tastoDi(evento, "sagome.prima")
            || evento.key.startsWith("Arrow") || evento.key === "Shift" || evento.key === "Control" || evento.key === "Alt")) fermaLoScorrere();
    };
    document.addEventListener("keyup", tastoLasciato, true);
    window.addEventListener("blur", lasciaTutto);
    velo.addEventListener("pointerdown", (evento) => {
        const b = evento.target.closest('[data-sg="prima"],[data-sg="dopo"]');
        if (!b || evento.button !== 0 || !s.video) return;
        const verso = b.dataset.sg === "prima" ? -1 : 1;
        clearTimeout(sc.attesa);
        sc.attesa = setTimeout(() => { sc.saltaClic = cominciaAScorrere(verso, false); }, TENUTO_MS);
        b.setPointerCapture(evento.pointerId);
        const lascia = () => {
            clearTimeout(sc.attesa);
            if (sc.verso && !sc.tasto) fermaLoScorrere();
            b.removeEventListener("pointerup", lascia);
            b.removeEventListener("pointercancel", lascia);
            b.removeEventListener("lostpointercapture", lascia);
        };
        b.addEventListener("pointerup", lascia);
        b.addEventListener("pointercancel", lascia);
        b.addEventListener("lostpointercapture", lascia);
    });
    $("sg-raggio").addEventListener("input", (evento) => {
        s.raggio = Number(evento.target.value);
        $("sg-raggio-n").textContent = s.raggio;
    });
    $("sg-bordo").addEventListener("change", (evento) => { s.mostraBordo = evento.target.checked; ridisegna(); });
    window.addEventListener("resize", ridisegna);

    scegliStrumento("clic");
    velo.focus();
    function rigaQui() {
        return s.righe.find((riga) => riga.fotogramma === s.fotogramma) || null;
    }

    function inCorso() {
        return !!(s.seguita && STATI_IN_CORSO.includes(s.seguita.stato)) || insiemeInCorso() || propostaInCorso();
    }

    function propostaInCorso() {
        return !insieme() && !!s.proposta && STATI_IN_CORSO.includes(s.proposta.stato);
    }

    function testoDelleAggiunte(conti) {
        const unite = conti.unita || 0;
        const rifare = conti.da_rifare || 0;
        if (!unite && !rifare && conti.non_c_e) return "L'altro uguale non ha aggiunto niente alle sagome.";
        if (!unite && !rifare) return "L'altro uguale non ha aggiunto niente: forse è già dentro le sagome, o l'IA non l'ha trovato.";
        return `Altro uguale aggiunto in ${unite} fotogrammi: tornano da controllare, scorrili per confermarli.${rifare ? ` In ${rifare} fotogrammi dove prima non c'era niente l'IA lo cercherà di nuovo.` : ""}`;
    }

    function daGuardare() {
        const quali = (s.seguita && s.seguita.da_guardare) || [];
        return quali.filter((f) => vuotoQui(f) && !s.guardati.has(`${nodo}:${f}`));
    }

    function mostraDaGuardare() {
        const quali = inCorso() ? [] : daGuardare();
        const primi = quali.slice(0, 5).map((f) => f + 1).join(", ");
        const altri = quali.length > 5 ? ` e altri ${quali.length - 5}` : "";
        $("sg-da-guardare").textContent = !quali.length ? ""
            : quali.length === 1 ? `Il tuo «Non c'è» è rimasto, ma l'IA vede l'altro uguale nel fotogramma ${primi}.`
            : `I tuoi «Non c'è» sono rimasti, ma l'IA vede l'altro uguale in ${quali.length} fotogrammi: ${primi}${altri}.`;
        $("sg-riga-guarda").hidden = !quali.length;
    }

    function guardaIlProssimo() {
        const quali = daGuardare();
        if (!quali.length) return;
        const f = quali.find((x) => x >= s.fotogramma) ?? quali[0];
        s.guardati.add(`${nodo}:${f}`);
        vaiA(f);
        scrivi(`Fotogramma ${f + 1}: hai segnato «Non c'è», l'IA vede l'altro uguale. Se c'è, premi «C'è» e disegnalo. Se non c'è, lascia così.`);
    }

    async function aggiungiUnAltro() {
        if (s.aggiunta) { lasciaLAggiunta("Aggiunta annullata."); return; }
        if (!s.video || !s.righe.length) { scrivi("Prima fai la sagoma del primo nel video, poi aggiungi l'altro uguale.", true); return; }
        if (s.cambiata) {
            try { await inFila(() => salvaDaSolo()); } catch (errore) { return; }
            if (!s.vivo) return;
        }
        s.aggiunta = { fotogramma: s.fotogramma };
        s.punti = [];
        s.gesti = [];
        s.sam = null;
        s.base = null;
        s.caricando += 1;
        s.inCorso = null;
        s.chiedendo += 1;
        s.cambiata = false;
        mostraLAggiunta();
        ridisegna();
        scrivi("Disegna l'altro uguale in questo fotogramma (clic, pennello o contorno), poi Salva: l'IA lo segue in tutto il video e lo aggiunge alle sagome che hai già, senza toccare il primo. Esc per annullare.");
    }

    function lasciaLAggiunta(testo) {
        s.aggiunta = null;
        s.punti = [];
        s.gesti = [];
        s.sam = null;
        s.inCorso = null;
        s.chiedendo += 1;
        s.cambiata = false;
        mostraLAggiunta();
        caricaLaBase(rigaQui()).then(() => { if (s.vivo) ridisegna(); });
        ridisegna();
        scrivi(testo || "");
    }

    function mostraLAggiunta() {
        const tasto = $("sg-aggiungi");
        if (!tasto) return;
        tasto.textContent = s.aggiunta ? "Annulla l'aggiunta" : insieme() ? `Aggiungi un altro uguale a ${nome}` : "Aggiungi un altro uguale";
        tasto.classList.toggle("acceso", !!s.aggiunta);
    }

    async function salvaLAggiunta() {
        await aspettaSam();
        if (!s.vivo || !s.aggiunta) return;
        const pezzo = ritaglio();
        if (!pezzo) { scrivi("Disegna l'altro uguale in questo fotogramma, poi salva.", true); return; }
        const [larghezza, altezza] = s.griglia;
        scrivi("Mando l'altro uguale all'IA…");
        try {
            const dati = await chiedi(`/api/sagome/video/${foto}/${nodo}/aggiungi`, json({ larghezza, altezza, ...pezzo, fotogramma: s.fotogramma }));
            if (!s.vivo) return;
            if (dati.seguita) s.seguita = dati.seguita;
            s.guardati.clear();
            lasciaLAggiunta("L'IA segue l'altro uguale in tutto il video e lo aggiunge alle tue sagome.");
            await aggiorna();
        } catch (errore) {
            if (s.vivo) scrivi(errore.message, true);
        }
    }

    function testoDellaProposta() {
        const p = s.proposta;
        if (!p || insieme()) return "";
        if (p.stato === "in_coda") return p.attesa ? `Cerco dove sta, da ciò che hai insegnato: la scheda video la sta usando ${p.attesa}.` : "Cerco dove sta, da ciò che hai insegnato…";
        if (p.stato === "in_lavoro") return "Cerco dove sta, da ciò che hai insegnato…";
        if (p.stato === "niente" && !s.righe.length) return "Non l'ho trovato da solo: disegnalo tu.";
        return "";
    }

    function vuotoQui(f) {
        const vuoti = s.vuoti.get(nodo);
        return !!vuoti && vuoti.has(f);
    }

    function statoDi(riga, f) {
        if (!riga && vuotoQui(f)) return "assente";
        if (!riga) return s.seguita && s.seguita.stato === "seguita" ? "persa" : "vuota";
        if (riga.come !== "seguita") return "utente";
        if (!riga.buona) return "nonbuona";
        return riga.da_controllare ? "dubbia" : "sicura";
    }

    function giaFatta(riga) {
        return !!riga.controllata && !riga.da_controllare;
    }

    const NOMI = { utente: "tua", sicura: "seguita", dubbia: "da controllare", nonbuona: "non buona", persa: "persa", assente: "non c'è", vuota: "" };

    function copiaIDettagli() {
        copiaDalTasto($("sg-copia"), $("sg-passi"));
    }

    function disegnaStriscia() {
        if (!s.video) return;
        const per = new Map(s.righe.map((riga) => [riga.fotogramma, riga]));
        const striscia = $("sg-striscia");
        const html = Array.from({ length: s.video.quanti }, (_, i) => {
            const riga = per.get(i);
            const quale = statoDi(riga, i);
            const segno = segniAccesi() ? pr.segni.indexOf(i) : -1;
            const fatta = riga && riga.come === "seguita" && riga.controllata ? " controllata" : "";
            return `<button type="button" role="option" class="sg-fg ${quale}${fatta}${segno >= 0 ? " segno" : ""}" data-fg="${i}" aria-selected="false" title="Fotogramma ${i + 1}${NOMI[quale] ? ": " + NOMI[quale] : ""}"></button>`;
        }).join("");
        if (html !== vc.striscia) {
            striscia.innerHTML = html;
            vc.striscia = html;
        }
        const prima = striscia.querySelector(".sg-fg.qui");
        const ora = striscia.children[s.fotogramma];
        if (prima !== ora) {
            if (prima) { prima.classList.remove("qui"); prima.setAttribute("aria-selected", "false"); }
            if (ora) { ora.classList.add("qui"); ora.setAttribute("aria-selected", "true"); }
        }
        const riga = rigaQui();
        const quale = statoDi(riga, s.fotogramma);
        const secondi = ((s.video.inizio || 0) + (s.video.istanti[s.fotogramma] || 0)) / 1000;
        const proposta = riga && riga.proposta ? " · proposta da ciò che hai insegnato" : "";
        $("sg-qui").textContent = `${insieme() ? nome + " · " : ""}${s.fotogramma + 1} di ${s.video.quanti} · ${secondi.toFixed(2)} s${NOMI[quale] ? " · " + NOMI[quale] : ""}${proposta}`;
        const seguita = s.seguita || {};
        $("sg-seguita").textContent = insiemeInCorso() ? testoInsieme() : seguita.stato === "in_lavoro" ? `${seguita.aggiunta ? "L'IA segue l'altro uguale…" : "L'IA la sta seguendo…"} ${seguita.fatti || 0} di ${seguita.quanti || s.video.quanti}`
            : seguita.stato === "in_coda" ? testoInFila(seguita)
            : seguita.stato === "guasta" ? (seguita.guasto || "Il seguito non è riuscito.")
            : seguita.stato === "fermata" ? "Seguito fermato."
            : seguita.stato === "seguita" && seguita.aggiunte ? testoDelleAggiunte(seguita.aggiunte)
            : seguita.stato === "seguita" && seguita.mancano > 0 ? `Seguiti ${BLOCCO_DEL_SEGUITO} alla volta: ne mancano ${seguita.mancano}, partono da soli quando ti avvicini.`
            : insieme() ? testoInsieme() : testoDellaProposta();
        mostraDaGuardare();
        const passi = seguita.stato === "guasta" ? (seguita.dettaglio || "") : "";
        $("sg-dettaglio").hidden = !passi;
        $("sg-passi").textContent = passi ? `Sagome nel video\n${seguita.guasto || ""}\n${passi}` : "";
        const seguitaQui = !!(riga && riga.come === "seguita");
        $("sg-buona").hidden = !seguitaQui;
        $("sg-non-buona").hidden = !seguitaQui;
        if (seguitaQui) {
            $("sg-buona").classList.toggle("acceso", riga.buona && !riga.da_controllare);
            $("sg-non-buona").classList.toggle("acceso", !riga.buona);
        }
        const giro = giroAttuale();
        const restano = !!giro && giro.mancano > 0;
        if (!insieme()) {
            $("sg-segui").disabled = inCorso() || !s.righe.some((x) => x.come !== "seguita" || (x.proposta && x.buona));
            $("sg-segui").textContent = restano ? "Segui ancora" : "Segui di nuovo";
            $("sg-segui").title = $("sg-segui").disabled
                ? (inCorso() ? perCheAspetta() : "Prima disegna la sagoma in almeno un fotogramma: le seguite partono da una tua")
                : `Fai seguire la sagoma per i prossimi ${BLOCCO_DEL_SEGUITO} fotogrammi, da dove sei`;
        }
        $("sg-segui-tutto").hidden = !restano;
        $("sg-aggiungi").hidden = !s.righe.length;
        $("sg-aggiungi").disabled = !s.aggiunta && inCorso();
        $("sg-segui-tutto").disabled = inCorso();
        $("sg-togli").hidden = !(riga && riga.come !== "seguita");
        const vuoto = vuotoQui(s.fotogramma);
        $("sg-non-ce").textContent = vuoto ? "C'è" : "Non c'è";
        $("sg-non-ce").classList.toggle("acceso", vuoto);
        $("sg-non-ce").title = vuoto ? `Togli il segno «non c'è»${tra("sagome.non_ce")}: qui la cosa c'è, disegnala` : `Qui la cosa non c'è${tra("sagome.non_ce")}: la sagoma sparisce e l'IA impara a non inventarla nei fotogrammi dopo`;
        if (ora && vc.vistoQui !== s.fotogramma) {
            vc.vistoQui = s.fotogramma;
            ora.scrollIntoView({ block: "nearest", inline: "nearest" });
        }
        mostraIlControllo();
        segnaLInsieme();
        disegnaISegni();
    }

    async function aggiorna() {
        clearTimeout(s.giro);
        const primaInCorso = inCorso();
        const propostaPrima = propostaInCorso();
        try {
            const dati = insieme() ? await leggiInsieme() : await chiedi(`/api/sagome/video/${foto}/${nodo}?proponi=1`);
            if (!s.vivo) return;
            s.righe = dati.fotogrammi;
            s.seguita = dati.seguita;
            s.proposta = insieme() ? null : dati.proposta || null;
            if (!insieme()) s.vuoti.set(nodo, new Set(dati.assenti || []));
            rimettiIVoti();
        } catch (errore) {
            if (!s.vivo) return;
            scrivi(errore.message, true);
        }
        disegnaStriscia();
        if (propostaPrima && s.proposta && s.proposta.stato === "fatta" && s.proposta.fotogramma != null
            && !s.gesti.length && !s.punti.length && !s.inCorso) vaiA(s.proposta.fotogramma);
        if (pannello && primaInCorso && !inCorso()) rileggiLeParole();
        if (inCorso()) {
            s.giro = setTimeout(async () => {
                const prima = rigaQui();
                await aggiorna();
                const dopo = rigaQui();
                if (!s.gesti.length && !s.punti.length && (prima && prima.id) !== (dopo && dopo.id)) vaiA(s.fotogramma);
            }, OGNI_QUANTO);
        }
    }

    function passa(verso) {
        buonaDaSola();
        if (live === "movimento" && verso < 0 && s.fotogramma === 0) { passaDiLa(null); return false; }
        vaiA(s.fotogramma + verso);
        return true;
    }

    function buonaDaSola() {
        if (vc.acceso || s.cambiata || salvoQui() || s.gesti.length || s.punti.length || s.inCorso) return;
        const riga = rigaQui();
        if (!riga || riga.come !== "seguita" || giaFatta(riga) || vc.votati.has(riga.id) || vuotoQui(s.fotogramma)) return;
        if (vc.mostrato !== s.fotogramma) return;
        votaQui(riga, true);
    }

    async function nonCe() {
        if (!s.video || s.fotogramma < 0 || insiemeInCorso()) return;
        if (salvoQui() || s.inCorso) { scrivi("Salvo la sagoma di prima, un attimo…"); return; }
        const f = s.fotogramma;
        const id = nodo;
        const togli = vuotoQui(f);
        Object.assign(s, { gesti: [], punti: [], sam: null, base: null, cambiata: false });
        const vuoti = new Set(s.vuoti.get(id) || []);
        if (togli) vuoti.delete(f); else vuoti.add(f);
        s.vuoti.set(id, vuoti);
        if (!togli) s.righe = s.righe.filter((riga) => riga.fotogramma !== f);
        vaiSubito(f);
        try {
            const dati = await chiedi(togli ? "/api/sagome/assente/togli" : "/api/sagome/assente", json({
                scatto_id: scatto, file_id: foto, nodo_id: id, fotogramma: f,
                ...(insieme() ? { segui: false } : {}),
            }));
            if (!s.vivo) return;
            scrivi(togli ? `Fotogramma ${f + 1}: tolto il segno «non c'è».`
                : dati && dati.confermato ? `Fotogramma ${f + 1}: confermato, non c'è. Quelli dopo restano come sono.`
                : insieme() ? `Fotogramma ${f + 1}: non c'è. Premi «Segui» per far rifare all'IA quelli dopo di ${nome}.`
                : `Fotogramma ${f + 1}: non c'è. L'IA rifà quelli dopo sapendolo.`);
        } catch (errore) {
            if (!s.vivo) return;
            scrivi(`${errore.message} (fotogramma ${f + 1}: il segno «non c'è» non è stato salvato)`, true);
        }
        await aggiorna();
        if (s.vivo && s.fotogramma === f && nodo === id && !s.gesti.length && !s.punti.length) vaiSubito(f);
    }

    function segnaBuona(buona) {
        if (vc.acceso) { votaVeloce(buona); return; }
        const riga = rigaQui();
        if (!riga || riga.come !== "seguita") return;
        votaQui(riga, buona);
    }

    function votaQui(riga, buona) {
        const prima = { buona: riga.buona, controllata: riga.controllata, da_controllare: riga.da_controllare };
        const voto = { buona, fotogramma: riga.fotogramma };
        vc.votati.set(riga.id, voto);
        rimettiIVoti();
        disegnaStriscia();
        const finito = () => { if (vc.votati.get(riga.id) === voto) vc.votati.delete(riga.id); };
        chiedi(`/api/sagome/${riga.id}/buona`, json({ buona, vista: vistaDi(riga), elenco: false })).then(finito, (errore) => {
            if (!s.vivo || vc.votati.get(riga.id) !== voto) return;
            finito();
            const ancora = s.righe.find((x) => x.id === riga.id && x.fotogramma === riga.fotogramma);
            if (ancora) Object.assign(ancora, prima);
            scrivi(`${errore.message} (fotogramma ${riga.fotogramma + 1}: il voto non è stato salvato)`, true);
            disegnaStriscia();
        });
    }

    function fpsDelVideo() {
        const istanti = (s.video && s.video.istanti) || [];
        const passi = [];
        for (let i = 1; i < istanti.length; i += 1) {
            const passo = istanti[i] - istanti[i - 1];
            if (passo > 0) passi.push(passo);
        }
        if (!passi.length) return FPS_SE_NON_SO;
        passi.sort((a, b) => a - b);
        return Math.max(SCORRE_DA_FPS, 1000 / passi[Math.floor(passi.length / 2)]);
    }

    function cominciaAScorrere(verso, daTastiera) {
        if (!s.video || !s.vivo || sc.verso) return false;
        if (s.cambiata || s.gesti.length || s.punti.length || s.inCorso || s.samInCorso) return false;
        sc.verso = verso;
        sc.tasto = daTastiera;
        sc.inizio = performance.now();
        sc.ultimo = sc.inizio;
        sc.ogni = fpsDelVideo();
        sc.visti = [];
        sc.giro = requestAnimationFrame(scorri);
        return true;
    }

    function lasciaTutto() {
        sc.tenuto = false;
        clearTimeout(sc.attesa);
        fermaLoScorrere();
    }

    function fermaLoScorrere() {
        if (!sc.verso) return;
        cancelAnimationFrame(sc.giro);
        const fermo = performance.now();
        sc.verso = 0;
        sc.tasto = false;
        tieniIVisti(fermo);
        sc.visti = [];
        mandaIVoti();
    }

    function velocita(ora) {
        const quanto = Math.min(1, (ora - sc.inizio) / SCORRE_ACCELERA_MS);
        return SCORRE_DA_FPS + (sc.ogni - SCORRE_DA_FPS) * quanto;
    }

    function prontoDaMostrare(f) {
        const foto = vc.pronti.get(indirizzoDellaFoto(f));
        if (!foto || !foto.decodificata) return false;
        const pronta = (quale) => (vc.basi.get(indirizzoDellaMaschera(quale)) || {}).fatta === true;
        if (!righeDegliAltri(f).every(pronta)) return false;
        const riga = s.righe.find((x) => x.fotogramma === f);
        if (!riga) return true;
        return pronta(riga);
    }

    function righeDegliAltri(f) {
        if (!s.video || !insieme()) return [];
        return s.multi.scelti.filter((id) => id !== nodo)
            .map((id) => righeDi(id).find((x) => x.fotogramma === f)).filter(Boolean);
    }

    function scorri(ora) {
        if (!sc.verso || !s.vivo) return;
        tieniIVisti(ora);
        const prossimo = s.fotogramma + sc.verso;
        if (prossimo < 0 || prossimo >= s.video.quanti) { fermaLoScorrere(); return; }
        if (s.cambiata || s.gesti.length || s.punti.length || s.inCorso) { fermaLoScorrere(); return; }
        const tocca = vc.mostrato === s.fotogramma && ora - sc.ultimo >= 1000 / velocita(ora);
        if (tocca && (prontoDaMostrare(prossimo) || ora - sc.ultimo >= ASPETTA_AL_MASSIMO_MS)) {
            ricordaIlVisto();
            sc.ultimo = ora;
            vaiSubito(prossimo);
        }
        if (performance.now() - (sc.mandato || 0) >= VOTI_OGNI_MS) mandaIVoti();
        sc.giro = requestAnimationFrame(scorri);
    }

    function ricordaIlVisto() {
        if (vc.acceso || vc.mostrato !== s.fotogramma) return;
        const riga = rigaQui();
        if (!riga || riga.come !== "seguita" || giaFatta(riga) || vc.votati.has(riga.id) || vuotoQui(s.fotogramma)) return;
        sc.visti.push({ riga, quando: vc.mostratoDa });
    }

    function tieniIVisti(finoA) {
        while (sc.visti.length && sc.visti[0].quando <= finoA) {
            const { riga } = sc.visti.shift();
            if (giaFatta(riga) || vc.votati.has(riga.id)) continue;
            const voto = { buona: true, fotogramma: riga.fotogramma };
            vc.votati.set(riga.id, voto);
            sc.daMandare.push({ riga, voto, prima: { buona: riga.buona, controllata: riga.controllata, da_controllare: riga.da_controllare } });
        }
    }

    function mandaIVoti() {
        sc.mandato = performance.now();
        if (sc.mandando || !sc.daMandare.length) return;
        const pacco = sc.daMandare.splice(0, VOTI_INSIEME);
        rimettiIVoti();
        disegnaStriscia();
        const voti = pacco.map(({ riga }) => ({ id: riga.id, vista: vistaDi(riga) }));
        const finito = ({ riga, voto }) => { if (vc.votati.get(riga.id) === voto) vc.votati.delete(riga.id); };
        const torna = ({ riga, voto, prima }) => {
            if (vc.votati.get(riga.id) !== voto) return;
            vc.votati.delete(riga.id);
            const ancora = s.righe.find((x) => x.id === riga.id && x.fotogramma === riga.fotogramma);
            if (ancora) Object.assign(ancora, prima);
        };
        sc.mandando = chiedi("/api/sagome/buone", json({ voti })).then((dati) => {
            const cambiate = new Set(dati.cambiate || []);
            pacco.forEach((voce) => (cambiate.has(voce.riga.id) ? torna(voce) : finito(voce)));
            if (s.vivo && cambiate.size) disegnaStriscia();
        }, (errore) => {
            pacco.forEach(torna);
            if (s.vivo) {
                scrivi(`${errore.message} (${pacco.length} fotogrammi visti scorrendo: il voto Buona non è stato salvato)`, true);
                disegnaStriscia();
            }
        }).finally(() => {
            sc.mandando = null;
            if (s.vivo && sc.daMandare.length) mandaIVoti();
        });
    }

    function testoInFila(giro) {
        if (giro.attesa === "mentre_disegni") return "In pausa mentre disegni: riparte da sola quando ti fermi per qualche secondo.";
        if (giro.attesa) return `In fila: la scheda video la sta usando ${giro.attesa}.`;
        return "In fila per la scheda video…";
    }

    function perCheAspetta() {
        const giro = giroAttuale() || {};
        return giro.stato === "in_coda" ? testoInFila(giro) : "Aspetta: l'IA sta già seguendo";
    }

    function giroAttuale() {
        return insiemeInCorso() ? s.multi.insieme : s.seguita;
    }

    function margineDelSeguito(giro) {
        if (!giro.ms_per_fotogramma) return MARGINE_DI_PARTENZA;
        return Math.ceil(giro.ms_per_fotogramma * BLOCCO_DEL_SEGUITO / Math.max(1, vc.passoMs));
    }

    function ripartiSeServe() {
        const giro = s.seguita;
        if (!giro || giro.stato !== "seguita" || !(giro.mancano > 0) || giro.prossimo == null) return;
        if (inCorso() || s.ripartendo) return;
        if (Math.abs(giro.prossimo - s.fotogramma) > margineDelSeguito(giro)) return;
        s.ripartendo = true;
        (insieme() ? seguiSoloQuesto() : seguiDiNuovo()).finally(() => { s.ripartendo = false; });
    }

    async function seguiSoloQuesto() {
        try {
            await chiedi(`/api/sagome/video/${foto}/${nodo}/segui`, json({ dove: s.fotogramma, tutto: false }));
            await aggiorna();
        } catch (errore) {
            scrivi(errore.message, true);
        }
    }

    async function seguiDiNuovo(tutto = false) {
        if (insieme()) { await seguiQuestoInsieme(tutto); return; }
        try {
            await chiedi(`/api/sagome/video/${foto}/${nodo}/segui`, json({ dove: s.fotogramma, tutto }));
            await aggiorna();
        } catch (errore) {
            scrivi(errore.message, true);
        }
    }

    function preparaLaBase(indirizzo) {
        const pronta = vc.basi.get(indirizzo);
        if (pronta) return pronta.promessa;
        const voce = { fatta: false };
        voce.promessa = sorgenteDi(indirizzo).then((url) => {
            if (!s.vivo) throw new Error("chiusa");
            usaUrl(url);
            return carica(url).finally(() => lasciaUrl(url));
        }).then((img) => {
            const tela_ = soloIlBianco(img);
            voce.img = tela_;
            voce.fatta = true;
            return tela_;
        });
        voce.promessa.catch(() => { if (vc.basi.get(indirizzo) === voce) vc.basi.delete(indirizzo); });
        vc.basi.set(indirizzo, voce);
        return voce.promessa;
    }

    async function caricaLaBase(riga) {
        const numero = ++s.caricando;
        s.base = null;
        if (!riga) return;
        try {
            const img = await preparaLaBase(indirizzoDellaMaschera(riga));
            if (numero !== s.caricando || !s.vivo) return;
            const [gl, ga] = s.griglia;
            s.base = { img, come: riga.come === "seguita" ? "clic" : riga.come, x: riga.x * gl, y: riga.y * ga, w: riga.w * gl, h: riga.h * ga };
        } catch (errore) {
            if (numero !== s.caricando || !s.vivo) return;
            scrivi("Non riesco a leggere la sagoma salvata.", true);
        }
    }

    function salvoQui() {
        return s.fermi > 0 || (!!s.video && s.inFila.has(s.fotogramma));
    }

    function vaiA(f) {
        if (!s.video) return;
        if (s.aggiunta) lasciaLAggiunta("Aggiunta annullata: hai cambiato fotogramma.");
        if (!s.cambiata) { vaiSubito(f); return; }
        if (s.samInCorso) { dopoIlSalvataggio(() => vaiSubito(f)); return; }
        const pacco = fotografa();
        vaiSubito(f);
        if (pacco) inSottofondo(pacco);
    }

    function inFila(lavoro) {
        const prima = s.salvando || Promise.resolve();
        const dopo = prima.then(lavoro);
        s.salvando = dopo;
        dopo.finally(() => { if (s.salvando === dopo) s.salvando = null; });
        return dopo;
    }

    function dopoIlSalvataggio(poi) {
        s.fermi += 1;
        const lavoro = inFila(() => salvaDaSolo()).then(() => { if (s.vivo) poi(); }, () => null);
        lavoro.finally(() => { s.fermi -= 1; });
        return lavoro;
    }

    function fotografa() {
        if (s.aggiunta || !s.cambiata || !s.griglia || !siDisegnaQui() || insiemeInCorso()) return null;
        const pezzo = ritaglio();
        s.cambiata = false;
        if (!pezzo) return null;
        const [larghezza, altezza] = s.griglia;
        return {
            fotogramma: s.fotogramma, nome,
            corpo: {
                scatto_id: scatto, file_id: foto, nodo_id: nodo, come: come(),
                larghezza, altezza, ...pezzo, fotogramma: s.fotogramma,
                ...(insieme() ? { segui: false } : {}),
            },
        };
    }

    function inSottofondo(pacco) {
        const f = pacco.fotogramma;
        s.inFila.set(f, (s.inFila.get(f) || 0) + 1);
        const lascia = () => {
            const quante = (s.inFila.get(f) || 1) - 1;
            if (quante > 0) s.inFila.set(f, quante); else s.inFila.delete(f);
        };
        return inFila(async () => {
            try {
                const dati = await chiedi("/api/sagome/salva", json(pacco.corpo));
                if (quandoCambia) quandoCambia(dati.sagome);
                if (dati.seguita) s.seguita = dati.seguita;
                lascia();
                if (!s.vivo) return;
                scrivi(`Salvata da sola la sagoma di ${pacco.nome}.`);
                await aggiorna();
                if (s.vivo && s.fotogramma === f && !s.cambiata && !s.gesti.length && !s.punti.length) vaiSubito(f);
            } catch (errore) {
                lascia();
                if (s.vivo) scrivi(`Non sono riuscito a salvare la sagoma del fotogramma ${f + 1}: ${errore.message}. Torna lì e ridisegnala.`, true);
            }
        });
    }

    function vaiSubito(f) {
        const nuovo = Math.max(0, Math.min(s.video.quanti - 1, f));
        s.fotogramma = nuovo;
        s.punti = [];
        s.gesti = [];
        s.sam = null;
        s.inCorso = null;
        s.chiedendo += 1;
        misuraIlPasso(nuovo);
        ripartiSeServe();
        const indirizzo = indirizzoDellaFoto(nuovo);
        const riga = rigaQui();
        disegnaStriscia();
        const base = Promise.all([caricaLaBase(riga),
            ...righeDegliAltri(nuovo).map((altra) => preparaLaBase(indirizzoDellaMaschera(altra)).catch(() => null))]);
        sorgenteDi(indirizzo).then(async (sorgente) => {
            if (nuovo !== s.fotogramma || !s.vivo) return;
            usaUrl(sorgente);
            if (immagine.getAttribute("src") !== sorgente || !immagine.complete) {
                const pronta = new Image();
                pronta.src = sorgente;
                await pronta.decode().catch(() => {});
            }
            await base;
            if (nuovo !== s.fotogramma || !s.vivo) { lasciaUrl(sorgente); return; }
            const mostra = () => { if (nuovo === s.fotogramma && s.vivo) { ridisegna(); segnaMostrato(nuovo); } };
            if (immagine.getAttribute("src") === sorgente && immagine.complete) { lasciaUrl(sorgente); mostra(); }
            else {
                immagine.onload = mostra;
                immagine.src = sorgente;
                immagine.decode().catch(() => {}).finally(() => lasciaUrl(sorgente));
                if (immagine.complete) { immagine.onload = null; mostra(); }
            }
            precaricaIntorno();
        });
    }

    function misuraIlPasso(nuovo) {
        const ora = performance.now();
        const prima = vc.mostrato;
        if (prima >= 0 && nuovo !== prima) vc.verso = nuovo > prima ? 1 : -1;
        const trascorso = ora - vc.ultimoPasso;
        if (vc.ultimoPasso && trascorso < PASSO_CONTINUO_MS && Math.abs(nuovo - prima) === 1) {
            vc.passoMs += PESO_DEL_NUOVO * (trascorso - vc.passoMs);
        }
        vc.ultimoPasso = ora;
    }

    function quantiAvanti() {
        const servono = Math.ceil(vc.caricaMs / Math.max(1, vc.passoMs)) + 1;
        return Math.max(AVANTI_MINIMI, Math.min(AVANTI_MASSIMI, servono));
    }

    function precaricaIntorno() {
        if (!s.video || !s.vivo) return;
        const qui = s.fotogramma;
        const vicini = [];
        if (vc.acceso) {
            const prossimo = daControllare(qui, 1);
            if (prossimo !== null) vicini.push(prossimo);
        }
        for (let i = 1; i <= quantiAvanti(); i += 1) vicini.push(qui + vc.verso * i);
        for (let i = 1; i <= INDIETRO; i += 1) vicini.push(qui - vc.verso * i);
        const dentro = [...new Set(vicini)].filter((f) => f >= 0 && f < s.video.quanti);
        const indirizzi = dentro.flatMap(indirizziDi);
        tieniSolo([...indirizziDi(qui), ...indirizzi]);
        indirizzi.forEach(precarica);
        dentro.forEach((f) => {
            const riga = s.righe.find((x) => x.fotogramma === f);
            (riga ? [riga] : []).concat(righeDegliAltri(f)).forEach((quale) => preparaLaBase(indirizzoDellaMaschera(quale)).catch(() => {}));
        });
    }

    function indirizzoDellaFoto(f) {
        return indirizzoDelFotogramma(foto, s.video, f);
    }

    function indirizzoDelFotogramma(file, dati, f) {
        const istanteQui = (dati.inizio || 0) + (dati.istanti[f] || 0);
        return `/fotogramma/${file}?sotto=1&numero=${f}&istante=${istanteQui}&lato=1600`;
    }

    function indirizzoDellaMaschera(riga) {
        return `/api/sagome/${riga.id}/maschera?v=${encodeURIComponent(riga.id + "-" + riga.area)}`;
    }

    function sorgenteDi(indirizzo) {
        const voce = vc.pronti.get(indirizzo);
        return voce ? voce.promessa.catch(() => indirizzo) : Promise.resolve(indirizzo);
    }

    function precarica(indirizzo, subito = false) {
        if (vc.pronti.has(indirizzo)) return;
        const voce = { fermo: new AbortController(), url: null };
        const inizio = performance.now();
        voce.promessa = (lv.presi.get(indirizzo) || scarica(indirizzo, { signal: voce.fermo.signal, priority: subito ? "high" : "low" }))
            .then((dati) => {
                if (vc.pronti.get(indirizzo) !== voce) throw new Error("superata");
                vc.caricaMs += PESO_DEL_NUOVO * (performance.now() - inizio - vc.caricaMs);
                voce.url = URL.createObjectURL(dati);
                if (!dati.type.startsWith("image/")) return voce.url;
                const pronta = new Image();
                const url = voce.url;
                usaUrl(url);
                pronta.src = url;
                voce.immagine = pronta;
                const fatta = () => {
                    voce.decodificata = true;
                    lasciaUrl(url);
                    if (vc.pronti.get(indirizzo) !== voce) throw new Error("superata");
                    return url;
                };
                return pronta.decode().then(fatta, fatta);
            });
        voce.promessa.catch(() => {});
        vc.pronti.set(indirizzo, voce);
    }

    function usaUrl(url) {
        vc.inUso.set(url, (vc.inUso.get(url) || 0) + 1);
    }

    function lasciaUrl(url) {
        const quanti = (vc.inUso.get(url) || 1) - 1;
        if (quanti > 0) { vc.inUso.set(url, quanti); return; }
        vc.inUso.delete(url);
        if (vc.buttati.delete(url)) URL.revokeObjectURL(url);
    }

    function tieniSolo(indirizzi) {
        const tenuti = new Set(indirizzi);
        for (const indirizzo of vc.basi.keys()) if (!tenuti.has(indirizzo)) vc.basi.delete(indirizzo);
        vc.daButtare.forEach((url) => URL.revokeObjectURL(url));
        vc.daButtare = [];
        for (const [indirizzo, voce] of vc.pronti) {
            if (tenuti.has(indirizzo)) continue;
            vc.pronti.delete(indirizzo);
            voce.fermo.abort();
            if (!voce.url) continue;
            if (vc.inUso.has(voce.url)) vc.buttati.add(voce.url);
            else vc.daButtare.push(voce.url);
        }
        if (!tenuti.size && !s.vivo) vc.daButtare.splice(0).forEach((url) => URL.revokeObjectURL(url));
    }

    function indirizziDi(f) {
        const riga = s.righe.find((x) => x.fotogramma === f);
        return [indirizzoDellaFoto(f), ...(riga ? [riga] : []).concat(righeDegliAltri(f)).map(indirizzoDellaMaschera)];
    }

    function daControllare(da, verso) {
        const quali = s.righe.filter((riga) => riga.come === "seguita" && !giaFatta(riga) && riga.fotogramma !== da)
            .map((riga) => riga.fotogramma);
        if (!quali.length) return null;
        if (verso > 0) return quali.find((f) => f > da) ?? quali[0];
        return [...quali].reverse().find((f) => f < da) ?? quali[quali.length - 1];
    }

    function vaiAlProssimo(verso) {
        const prossimo = daControllare(s.fotogramma, verso);
        if (prossimo === null) {
            scrivi(inCorso() ? "Per ora hai controllato tutto: l'IA sta ancora seguendo, aspetta un momento."
                : "Hai controllato tutti i fotogrammi seguiti dall'IA.");
            disegnaStriscia();
            return;
        }
        vaiA(prossimo);
    }

    function vistaDi(riga) {
        return { fotogramma: riga.fotogramma, x: riga.x, y: riga.y, w: riga.w, h: riga.h, area: riga.area };
    }

    function rimettiIVoti() {
        s.righe.forEach((riga) => {
            const voto = vc.votati.get(riga.id);
            if (riga.come !== "seguita" || !voto || voto.fotogramma !== riga.fotogramma) return;
            riga.buona = voto.buona;
            riga.controllata = true;
            riga.da_controllare = false;
        });
    }

    function segnaMostrato(f) {
        if (vc.mostrato !== f) vc.mostratoDa = performance.now();
        vc.mostrato = f;
        $("sg-quadro").dataset.mostrato = String(f);
        sfumaQuellaDiPrima();
    }

    function votaVeloce(buona) {
        const riga = rigaQui();
        if (!riga || riga.come !== "seguita") return;
        if (vc.mostrato !== s.fotogramma) {
            scrivi("Aspetta che si veda il fotogramma, poi vota.");
            return;
        }
        if (s.gesti.length || s.punti.length || s.inCorso) {
            scrivi(`Hai già cominciato a correggere questo fotogramma: premi ${nomeDi("sagome.salva") || "Salva"} per salvare la correzione, oppure Annulla.`, true);
            return;
        }
        const prima = { buona: riga.buona, controllata: riga.controllata, da_controllare: riga.da_controllare };
        const voto = { buona, fotogramma: riga.fotogramma };
        vc.votati.set(riga.id, voto);
        rimettiIVoti();
        const finito = () => { if (vc.votati.get(riga.id) === voto) vc.votati.delete(riga.id); };
        chiedi(`/api/sagome/${riga.id}/buona`, json({ buona, vista: vistaDi(riga) })).then(finito, (errore) => {
            if (!s.vivo || vc.votati.get(riga.id) !== voto) return;
            finito();
            const ancora = s.righe.find((x) => x.id === riga.id && x.fotogramma === riga.fotogramma);
            if (ancora) Object.assign(ancora, prima);
            scrivi(`${errore.message} (fotogramma ${riga.fotogramma + 1}: il voto non è stato salvato)`, true);
            disegnaStriscia();
        });
        if (buona) {
            vaiAlProssimo(1);
            return;
        }
        disegnaStriscia();
        scrivi(`Segnata non buona. Correggila qui (clic, pennello o contorno) e premi ${nomeDi("sagome.salva") || "Salva"}: diventa una tua scelta e l'IA riparte da lì.${nomeDi("sagome.prossimo") ? ` Oppure premi ${nomeDi("sagome.prossimo")} per andare avanti.` : ""}`);
    }

    function accendiIlControllo(acceso) {
        vc.acceso = acceso;
        if (!acceso) {
            precaricaIntorno();
            mostraIlControllo();
            scrivi("");
            return;
        }
        scrivi(aiutoVeloce());
        const qui = rigaQui();
        if (qui && qui.come === "seguita" && !giaFatta(qui)) {
            mostraIlControllo();
            precaricaIntorno();
        } else vaiAlProssimo(1);
    }

    function mostraIlControllo() {
        if (!s.video) return;
        const seguite = s.righe.filter((riga) => riga.come === "seguita");
        const fatte = seguite.filter((riga) => riga.controllata);
        const tasto = $("sg-veloce");
        tasto.classList.toggle("acceso", vc.acceso);
        tasto.hidden = !seguite.length && !vc.acceso;
        const conta = $("sg-conta");
        conta.hidden = !vc.acceso && !(pannello && seguite.length);
        conta.textContent = `Controllati ${fatte.length} di ${seguite.length}`;
        const caselle = $("sg-striscia").children;
        fatte.forEach((riga) => caselle[riga.fotogramma]?.classList.add("controllata"));
    }

    function tastoVeloce(evento) {
        if (!s.video) return false;
        if (tastoDi(evento, "sagome.controllo")) {
            evento.preventDefault();
            if (vc.acceso || s.righe.some((riga) => riga.come === "seguita")) accendiIlControllo(!vc.acceso);
            return true;
        }
        if (!vc.acceso) return false;
        const riga = rigaQui();
        const libera = !s.gesti.length && !s.punti.length && !s.inCorso;
        const si = tastoDi(evento, "sagome.buona") || (tastoDi(evento, "sagome.salva") && libera && riga && riga.come === "seguita");
        if (si || tastoDi(evento, "sagome.non_buona")) {
            evento.preventDefault();
            if (!evento.repeat) votaVeloce(si);
            return true;
        }
        const salto = tastoDi(evento, "sagome.prossimo") ? 1 : tastoDi(evento, "sagome.precedente") ? -1 : 0;
        if (salto) {
            evento.preventDefault();
            vaiAlProssimo(salto);
            return true;
        }
        return false;
    }

    async function hoFinito(tasto) {
        if (tasto.dataset.sicuro !== "1") {
            tasto.dataset.sicuro = "1";
            tasto.textContent = "Cancello i fotogrammi preparati? Premi di nuovo";
            setTimeout(() => {
                if (!tasto.isConnected || tasto.dataset.sicuro !== "1") return;
                tasto.dataset.sicuro = "";
                tasto.textContent = "Ho finito con questo video";
            }, 5000);
            return;
        }
        tasto.dataset.sicuro = "";
        tasto.disabled = true;
        try {
            await chiedi(`/api/sagome/video/${foto}/finito`, { method: "POST" });
            tasto.textContent = "Fotogrammi preparati cancellati";
            scrivi("Le sagome restano. Se riapri questo video, i fotogrammi si preparano di nuovo.");
        } catch (errore) {
            tasto.disabled = false;
            tasto.textContent = "Ho finito con questo video";
            scrivi(errore.message, true);
        }
    }

    async function preparaIlVideo() {
        let dati;
        try {
            const prepara = chiedi(`/api/sagome/video/${foto}/prepara`, { method: "POST" });
            if (lv.pronto) prepara.catch(() => {});
            dati = lv.pronto || await prepara;
            while (s.vivo && dati.stato === "in_preparazione") {
                scrivi(dati.attesi ? `Preparo il video… ${dati.preparati} di ${dati.attesi} fotogrammi` : "Preparo il video…");
                await new Promise((fatto) => setTimeout(fatto, OGNI_QUANTO));
                dati = await chiedi(`/api/sagome/video/${foto}/pronto`);
            }
        } catch (errore) {
            if (s.vivo) scrivi(errore.message, true);
            sfumaQuellaDiPrima();
            return;
        }
        if (!s.vivo) return;
        if (dati.stato !== "pronto") { sfumaQuellaDiPrima(); scrivi(dati.guasto || "Il video non si è preparato.", true); return; }
        s.video = { quanti: dati.quanti, istanti: dati.istanti || [], inizio: dati.inizio || 0, larghezza: dati.larghezza, altezza: dati.altezza };
        s.griglia = [dati.larghezza, dati.altezza];
        ridisegna();
        const distanza = (i) => Math.abs(s.video.inizio + s.video.istanti[i] - istante);
        const vicino = s.video.istanti.reduce((meglio, _, i) => (distanza(i) < distanza(meglio) ? i : meglio), 0);
        $("sg-video").hidden = false;
        scrivi("");
        if (passaggio) {
            s.fotogramma = posto === null ? vicino : posto;
            precarica(indirizzoDellaFoto(s.fotogramma), true);
        }
        await aggiorna();
        if (!s.vivo) return;
        $("sg-striscia").inert = false;
        if (pannello) mostraIlModo();
        else scrivi("Clicca sulla cosa in questo fotogramma: SAM la contorna e poi l'IA la segue nel video. Se sbaglia, correggi col pennello o col contorno.");
        vaiA(posto === null ? vicino : posto);
    }

    function insieme() {
        return !!(s.multi && s.multi.scelti.length > 1);
    }

    function insiemeInCorso() {
        return insieme() && !!s.multi.insieme && STATI_IN_CORSO.includes(s.multi.insieme.stato);
    }

    function tintaDi(id) {
        if (!s.multi || !s.multi.colori.has(id)) return TINTE[0];
        return TINTE[s.multi.colori.get(id) % TINTE.length];
    }

    function nomeDi(id) {
        const voce = nodi.find((x) => x.nodo === id);
        return voce ? voce.nome : "";
    }

    function coloreLibero() {
        const usati = new Set(s.multi.scelti.map((id) => s.multi.colori.get(id) % TINTE.length));
        const libero = TINTE.findIndex((_, i) => !usati.has(i));
        return libero >= 0 ? libero : s.multi.scelti.length;
    }

    function righeDi(id) {
        if (!video && sagomaDi) {
            const fatta = sagomaDi(id);
            return fatta ? [{ ...fatta, fotogramma: -1 }] : [];
        }
        return (id === nodo ? s.righe : s.multi.righe.get(id)) || [];
    }

    function inSospeso(id) {
        const q = id === nodo ? s : s.multi.stati.get(id);
        return !!q && (id === nodo || q.fotogramma === s.fotogramma) && (q.gesti.length > 0 || !!q.sam);
    }

    function haSagoma(id) {
        return righeDi(id).some((riga) => riga.come !== "seguita") || inSospeso(id);
    }

    function statoDelNodo(id) {
        const seguita = (id === nodo ? s.seguita : s.multi.seguite.get(id)) || {};
        if (STATI_IN_CORSO.includes(seguita.stato)) return "l'IA la segue…";
        if (seguita.stato === "guasta") return "non riuscita";
        if (righeDi(id).some((riga) => riga.come === "seguita")) return "seguita";
        return haSagoma(id) ? "disegnata" : "da disegnare";
    }

    function apriINodi() {
        const fila = $("sg-nodi");
        if (!fila) return;
        if (!s.multi) {
            if (!nodi.some((x) => x.nodo === nodo)) nodi = [{ nodo, nome }, ...nodi];
            s.multi = { scelti: [nodo], colori: new Map([[nodo, 0]]), stati: new Map(), righe: new Map(), seguite: new Map(), insieme: null, figure: new Map() };
        }
        fila.hidden = !fila.hidden;
        const tasto = $("sg-piu");
        tasto.setAttribute("aria-expanded", String(!fila.hidden));
        tasto.classList.toggle("con", !fila.hidden);
        tasto.firstChild.textContent = fila.hidden ? "◌ " : "◉ ";
        disegnaINodi();
    }

    function disegnaINodi() {
        if (pannello) { disegnaLElenco(); return; }
        const fila = $("sg-nodi");
        if (!fila || !s.multi) return;
        const fermi = insiemeInCorso();
        fila.innerHTML = `<span class="sg-nodi-aiuto">Nodi da seguire insieme:</span>` + nodi.map(({ nodo: id, nome: chi }) => {
            const scelto = s.multi.scelti.includes(id);
            const attivo = id === nodo;
            const aiuto = scelto ? "Togli questo nodo da quelli da seguire" : "Aggiungi questo nodo a quelli da seguire insieme";
            return `<span class="sg-nodo${scelto ? " scelto" : ""}${attivo ? " attivo" : ""}" style="--sg-tinta: var(${scelto ? tintaDi(id) : "--linea-forte"})">`
                + `<button type="button" class="et-pillola et-sg-tasto${scelto ? " con" : ""}" data-sg="scegli-nodo" data-sg-nodo="${id}" aria-pressed="${scelto}" title="${aiuto}"${fermi ? " disabled" : ""}>${scelto ? "◉" : "◌"}</button>`
                + `<button type="button" class="sg-nodo-nome" data-sg="attiva-nodo" data-sg-nodo="${id}" aria-current="${attivo}" title="${scelto ? "Disegna la sagoma di questo nodo" : "Prima sceglilo col pallino"}"${scelto ? "" : " disabled"}>${scampa(chi)}${scelto ? `<span class="sg-nodo-stato" data-sg-stato="${id}">${statoDelNodo(id)}</span>` : ""}</button></span>`;
        }).join("");
        segnaLInsieme();
    }

    function segnaLInsieme() {
        const riquadro = $("sg-video");
        const tasto = $("sg-segui");
        if (!riquadro || !tasto) return;
        const si = insieme();
        riquadro.toggleAttribute("data-insieme", si);
        riquadro.style.setProperty("--sg-tinta", `var(${tintaDi(nodo)})`);
        if (si) {
            tasto.textContent = "Segui";
            tasto.title = `Fai seguire solo il nodo scelto, ${nome}, per i prossimi ${BLOCCO_DEL_SEGUITO} fotogrammi, da dove sei. Gli altri nodi restano come sono.`;
            tasto.disabled = inCorso() || !haSagoma(nodo);
        }
        mostraLAggiunta();
        segnaGliStati();
    }

    function segnaGliStati() {
        const fila = $("sg-nodi") || $("sg-elenco");
        if (!fila || !s.multi) return;
        const fermi = insiemeInCorso();
        fila.querySelectorAll("[data-sg-stato]").forEach((voce) => {
            const testo = testoDelNodo(Number(voce.dataset.sgStato));
            if (voce.textContent !== testo) voce.textContent = testo;
        });
        fila.querySelectorAll('[data-sg="scegli-nodo"]').forEach((b) => { b.disabled = fermi; });
    }

    function cliccaSuiNodi(b) {
        if (b.dataset.sg === "piu") { apriINodi(); return true; }
        if (b.dataset.sg === "sposta") { apriLoSpostamento(Number(b.dataset.sgNodo)); return true; }
        if (b.dataset.sg === "sposta-su") { scegliDoveSpostare(Number(b.dataset.sgNodo)); return true; }
        if (b.dataset.sg === "sposta-conferma") { confermaLoSpostamento(); return true; }
        if (b.dataset.sg === "sposta-chiudi") { chiudiLoSpostamento(); return true; }
        if (b.dataset.sg === "scegli-nodo") { scegliNodo(Number(b.dataset.sgNodo)); return true; }
        if (b.dataset.sg === "attiva-nodo") { scambia(Number(b.dataset.sgNodo)).then(() => { if (pannello) mostraIlModo(); }); return true; }
        if (b.dataset.sg === "modo") {
            const id = Number(b.dataset.sgNodo);
            MODI_RICORDATI.set(id, b.dataset.modo);
            scambia(id).then(mostraIlModo);
            return true;
        }
        return false;
    }

    function nomeDelNodo(id) {
        return (nodi.find((x) => x.nodo === id) || {}).nome || nome;
    }

    function apriLoSpostamento(id) {
        if (sp.lavoro) return;
        if (sp.da === id) { chiudiLoSpostamento(); return; }
        Object.assign(sp, { da: id, voci: [], scelto: null, errore: "" });
        disegnaLElenco();
        disegnaLoSpostamento();
        const casella = $("sg-sposta-cerca");
        if (casella) casella.focus();
        cercaDoveSpostare("");
    }

    function chiudiLoSpostamento() {
        if (sp.lavoro) return;
        Object.assign(sp, { da: null, voci: [], scelto: null, errore: "" });
        clearTimeout(sp.attesa);
        const scatola = $("sg-sposta");
        if (scatola) { scatola.hidden = true; scatola.innerHTML = ""; }
        disegnaLElenco();
    }

    function disegnaLoSpostamento() {
        const scatola = $("sg-sposta");
        if (!scatola || sp.da === null) return;
        scatola.hidden = false;
        const prima = `<div class="sg-etichetta">Sposta le sagome di «${scampa(nomeDelNodo(sp.da))}» su:</div>`;
        if (!$("sg-sposta-cerca")) {
            scatola.innerHTML = prima
                + `<input type="search" class="sg-perche" id="sg-sposta-cerca" maxlength="100" placeholder="Cerca un nodo o un oggetto" aria-label="Cerca dove spostare le sagome" autocomplete="off">`
                + `<div class="sg-sposta-voci" id="sg-sposta-voci" role="list"></div>`
                + `<div class="sg-sposta-fondo" id="sg-sposta-fondo"></div>`;
            $("sg-sposta-cerca").addEventListener("input", (evento) => {
                clearTimeout(sp.attesa);
                const testo = evento.target.value;
                sp.attesa = setTimeout(() => cercaDoveSpostare(testo), 150);
            });
        } else {
            scatola.querySelector(".sg-etichetta").outerHTML = prima;
        }
        $("sg-sposta-voci").innerHTML = sp.voci.length
            ? sp.voci.map((voce) => `<button type="button" class="sg-sposta-voce${sp.scelto && sp.scelto.id === voce.id ? " scelta" : ""}" role="listitem" data-sg="sposta-su" data-sg-nodo="${voce.id}"${sp.lavoro ? " disabled" : ""}><b>${scampa(voce.nome)}</b><small>${voce.oggetto ? "oggetto" : "nodo"}${voce.via ? ` · ${scampa(voce.via)}` : ""}</small></button>`).join("")
            : `<small class="sg-sposta-vuoto">Nessun nodo o oggetto con questo nome.</small>`;
        const fondo = $("sg-sposta-fondo");
        if (sp.scelto) {
            fondo.innerHTML = `<p class="sg-sposta-domanda">Sposto le sagome di «${scampa(nomeDelNodo(sp.da))}» su «${scampa(sp.scelto.nome)}», solo in questo scatto? «${scampa(nomeDelNodo(sp.da))}» sparisce da questo scatto. Dove «${scampa(sp.scelto.nome)}» ha già una sagoma, resta quella spostata.</p>`
                + `<span class="sg-fila"><button type="button" class="primario" data-sg="sposta-conferma"${sp.lavoro ? " disabled" : ""}>${sp.lavoro ? "Sposto…" : "Sposta"}</button>`
                + `<button type="button" data-sg="sposta-chiudi"${sp.lavoro ? " disabled" : ""}>Annulla</button></span>`;
        } else {
            fondo.innerHTML = `<span class="sg-fila"><button type="button" data-sg="sposta-chiudi">Annulla</button></span>`;
        }
        if (sp.errore) fondo.insertAdjacentHTML("afterbegin", `<p class="sg-sposta-errore" role="alert">${scampa(sp.errore)}</p>`);
    }

    async function cercaDoveSpostare(testo) {
        const numero = ++sp.giro;
        const da = sp.da;
        try {
            const dati = await chiedi(`/api/sagome/scatto/${scatto}/dove-spostare?da=${da}&cerca=${encodeURIComponent(testo)}`);
            if (numero !== sp.giro || sp.da !== da) return;
            sp.voci = dati.voci || [];
            if (sp.scelto && !sp.voci.some((x) => x.id === sp.scelto.id)) sp.voci = [sp.scelto, ...sp.voci];
            sp.errore = "";
        } catch (errore) {
            if (numero !== sp.giro) return;
            sp.errore = errore.message;
        }
        disegnaLoSpostamento();
    }

    function scegliDoveSpostare(id) {
        if (sp.lavoro) return;
        sp.scelto = sp.voci.find((x) => x.id === id) || null;
        sp.errore = "";
        disegnaLoSpostamento();
    }

    async function confermaLoSpostamento() {
        if (sp.lavoro || !sp.scelto || sp.da === null) return;
        if (insiemeInCorso()) { sp.errore = "Sto ancora seguendo le sagome: aspetta che finisca o fermalo, poi sposta."; disegnaLoSpostamento(); return; }
        const da = sp.da;
        const verso = sp.scelto;
        sp.lavoro = true;
        sp.errore = "";
        disegnaLoSpostamento();
        try {
            if (s.cambiata || s.salvando) await dopoIlSalvataggio(() => null);
            if (s.cambiata) throw new Error("Non sono riuscito a salvare la sagoma di prima: riprova.");
            const dati = await chiedi(`/api/sagome/scatto/${scatto}/sposta`, json({ da, a: verso.id }));
            sp.lavoro = false;
            if (quandoCambia) quandoCambia(dati.sagome);
            s.cambiata = false;
            await chiudi();
            if (quandoSposta) quandoSposta({ da, a: verso.id, sagome: dati.sagome });
        } catch (errore) {
            sp.lavoro = false;
            sp.errore = errore.message;
            if (s.vivo) disegnaLoSpostamento();
        }
    }

    async function scegliNodo(id) {
        if (!s.multi || insiemeInCorso()) return;
        const scelti = s.multi.scelti;
        if (scelti.includes(id)) {
            if (scelti.length === 1) return;
            s.multi.scelti = scelti.filter((x) => x !== id);
            s.multi.stati.delete(id);
            if (id === nodo) scambia(s.multi.scelti[0], true);
        } else {
            s.multi.colori.set(id, coloreLibero());
            s.multi.scelti = [...scelti, id];
            await scambia(id);
        }
        disegnaINodi();
        await aggiorna();
        if (!s.vivo) return;
        if (inSospeso(nodo)) ridisegna();
        else vaiA(s.fotogramma);
    }

    function scambia(id, lascia = false) {
        if (!s.multi || id === nodo || !s.multi.scelti.includes(id)) return Promise.resolve();
        if (s.aggiunta) lasciaLAggiunta("Aggiunta annullata: hai cambiato nodo.");
        if (!lascia && (s.cambiata || s.salvando)) return dopoIlSalvataggio(() => scambiaSubito(id, lascia));
        scambiaSubito(id, lascia);
        return Promise.resolve();
    }

    function scambiaSubito(id, lascia) {
        if (!lascia) {
            s.multi.stati.set(nodo, { punti: s.punti, gesti: s.gesti, sam: s.sam, base: s.base, samUsato: s.samUsato, manoUsata: s.manoUsata, fotogramma: s.fotogramma });
        }
        s.multi.righe.set(nodo, s.righe);
        s.multi.seguite.set(nodo, s.seguita);
        const ripreso = s.multi.stati.get(id);
        s.multi.stati.delete(id);
        const qui = ripreso && ripreso.fotogramma === s.fotogramma ? ripreso : null;
        nodo = id;
        nome = nomeDi(id);
        sagoma = null;
        s.chiedendo += 1;
        s.caricando += 1;
        s.inCorso = null;
        Object.assign(s, {
            punti: qui ? qui.punti : [], gesti: qui ? qui.gesti : [], sam: qui ? qui.sam : null,
            base: qui ? qui.base : null, samUsato: qui ? qui.samUsato : false, manoUsata: qui ? qui.manoUsata : false,
        });
        s.righe = video ? s.multi.righe.get(id) || [] : righeDi(id);
        s.seguita = s.multi.seguite.get(id) || null;
        if (!video && sagomaDi) {
            sagoma = sagomaDi(id);
            $("sg-togli").hidden = !sagoma;
        }
        $("sg-nome").textContent = nome;
        if (!pannello) velo.querySelector(".sg-scheda").setAttribute("aria-label", `Sagoma di ${nome}`);
        disegnaINodi();
        disegnaStriscia();
        if (!qui && s.griglia) {
            const numero = s.caricando + 1;
            caricaLaBase(rigaQui()).then(() => { if (numero === s.caricando) ridisegna(); });
        }
        ridisegna();
        scrivi(pannello && modoDi(id) === "parole" ? "" : `Ora disegni la sagoma di ${nome}: clicca sulla cosa o usa il pennello.`);
    }

    function mascheraDellAltro(id) {
        const q = s.multi.stati.get(id);
        if (q && q.fotogramma === s.fotogramma && (q.gesti.length || q.sam || q.base)) return maschera(q);
        const riga = righeDi(id).find((r) => r.fotogramma === s.fotogramma);
        if (!riga) return null;
        const chiave = `${riga.id}-${riga.area}`;
        const figura = (vc.basi.get(indirizzoDellaMaschera(riga)) || {}).img || s.multi.figure.get(chiave);
        if (figura === undefined) caricaLAltra(riga, chiave);
        if (!figura || typeof figura === "string") return null;
        const [gl, ga] = s.griglia;
        const c = tela(gl, ga);
        const g = c.getContext("2d");
        g.imageSmoothingEnabled = false;
        g.drawImage(figura, riga.x * gl, riga.y * ga, riga.w * gl, riga.h * ga);
        return c;
    }

    function caricaLAltra(riga, chiave) {
        const figure = s.multi.figure;
        if (figure.size >= FIGURE_TENUTE) figure.delete(figure.keys().next().value);
        figure.set(chiave, "attesa");
        carica(`/api/sagome/${riga.id}/maschera?v=${encodeURIComponent(chiave)}`).then((img) => {
            if (!s.vivo) return;
            figure.set(chiave, soloIlBianco(img));
            ridisegna();
        }, () => figure.set(chiave, "rotta"));
    }

    function disegnaGliAltri(g, scala, zona) {
        s.multi.scelti.filter((id) => id !== nodo).forEach((id) => {
            const m = mascheraDellAltro(id);
            if (!m) return;
            const colore = tono(tintaDi(id));
            const { tinta, fascia } = colora("altro", m, zona, colore + ALTRI_PIENI, colore + ALTRI_BORDI, Math.max(1, Math.round(scala)));
            if (fascia) {
                const t = tinta.getContext("2d");
                t.globalCompositeOperation = "source-over";
                t.drawImage(fascia, 0, 0);
            }
            g.drawImage(tinta, 0, 0);
        });
    }

    async function leggiInsieme() {
        const dati = await chiedi(`/api/sagome/insieme/${foto}?nodi=${s.multi.scelti.join(",")}`);
        if (!s.vivo || !s.multi) return { fotogrammi: s.righe, seguita: s.seguita };
        s.multi.insieme = dati.insieme;
        Object.entries(dati.nodi).forEach(([id, voce]) => {
            s.multi.righe.set(Number(id), voce.fotogrammi);
            s.multi.seguite.set(Number(id), voce.seguita);
            s.vuoti.set(Number(id), new Set(voce.assenti || []));
        });
        ridisegna();
        return dati.nodi[String(nodo)] || { fotogrammi: [], seguita: null };
    }

    function testoInsieme() {
        const giro = s.multi.insieme || {};
        const quanti = giro.nodi || s.multi.scelti.length;
        if (giro.stato === "in_lavoro") return `L'IA li sta seguendo tutti… ${giro.fatti || 0} di ${giro.quanti || s.video.quanti} · ${quanti} nodi`;
        if (giro.stato === "in_coda") return testoInFila(giro);
        if (giro.stato === "guasta") return giro.guasto || "Il seguito non è riuscito.";
        if (giro.stato === "fermata") return "Seguito fermato.";
        if (giro.stato === "seguita" && giro.mancano > 0) return `Seguiti ${BLOCCO_DEL_SEGUITO} alla volta (${quanti} nodi): ne mancano ${giro.mancano}, partono da soli quando ti avvicini.`;
        if (giro.stato === "seguita") return `Fatto: l'IA ha seguito ${quanti} nodi nel video.`;
        return `${s.multi.scelti.length} nodi scelti: «Segui» fa seguire solo quello scelto, ${nome}.`;
    }

    async function seguiQuestoInsieme(tutto = false) {
        if (!haSagoma(nodo)) return;
        await aspettaSam();
        if (!s.vivo) return;
        const [larghezza, altezza] = s.griglia;
        try {
            const pezzo = inSospeso(nodo) ? ritaglio(s) : null;
            if (pezzo) {
                scrivi(`Salvo la sagoma di ${nome}…`);
                const salvata = await chiedi("/api/sagome/salva", json({
                    scatto_id: scatto, file_id: foto, nodo_id: nodo, come: come(s),
                    larghezza, altezza, ...pezzo, fotogramma: s.fotogramma, segui: false,
                }));
                if (quandoCambia) quandoCambia(salvata.sagome);
                s.cambiata = false;
            }
            if (!s.vivo) return;
            await chiedi(`/api/sagome/video/${foto}/${nodo}/segui`, json({ dove: s.fotogramma, tutto }));
            if (!s.vivo) return;
            scrivi(`L'IA segue ${nome} nel video: guarda la striscia sotto. Gli altri nodi restano come sono.`);
            await aggiorna();
            vaiA(s.fotogramma);
        } catch (errore) {
            scrivi(errore.message, true);
        }
    }

    function modoDi(id) {
        if (id < 0) return "sagoma";
        return pannello ? MODI_RICORDATI.get(id) || "sagoma" : "sagoma";
    }

    function contaQui() {
        const dati = parole.get(nodo);
        return !!(s.video && dati && dati.conta_le_volte);
    }

    function siDisegnaQui() {
        return modoDi(nodo) !== "parole" || contaQui();
    }

    function segniAccesi() {
        const dati = parole.get(nodo);
        return !!(pannello && s.video && modoDi(nodo) === "parole" && dati && dati.volte && dati.volte.stato === "contate");
    }

    function rileggiLaFoto(testo) {
        sagoma = sagomaDi ? sagomaDi(nodo) : null;
        s.righe = righeDi(nodo);
        s.punti = [];
        s.gesti = [];
        s.sam = null;
        s.inCorso = null;
        s.chiedendo += 1;
        $("sg-togli").hidden = !sagoma;
        const numero = s.caricando + 1;
        caricaLaBase(rigaQui()).then(() => { if (numero === s.caricando) ridisegna(); });
        disegnaINodi();
        scrivi(testo);
    }

    function nomeDelFiglio(dati, id) {
        const figlio = (dati.figli || []).find((x) => x.nodo_id === id);
        return figlio ? figlio.nome : "";
    }

    function testoDelNodo(id) {
        if (modoDi(id) !== "parole") return statoDelNodo(id);
        const dati = parole.get(id);
        if (!dati) return "a parole";
        if (dati.stato === "senza_frasi") return "senza frasi";
        if (dati.stato !== "pronta") return "l'IA non può leggerlo";
        if (dati.risposta) return dati.risposta.giusta ? "risposto: sì" : "risposto: no";
        if (dati.volte && dati.volte.stato === "contate") return `${dati.volte.volte} ${dati.volte.volte === 1 ? "volta contata" : "volte contate"}`;
        return dati.propone ? (dati.incerta ? "propone, ma è incerta" : "propone sì") : "non lo vede";
    }

    function disegnaLElenco() {
        const elenco = $("sg-elenco");
        if (!elenco || !s.multi) return;
        const riga = ({ nodo: id, nome: chi }) => {
            const attivo = id === nodo;
            const modo = modoDi(id);
            const oggetto = id < 0;
            return `<div class="sg-riga-nodo${attivo ? " attivo" : ""}" role="listitem" style="--sg-tinta: var(${tintaDi(id)})">`
                + `<button type="button" class="sg-riga-nome" data-sg="attiva-nodo" data-sg-nodo="${id}" aria-current="${attivo}" title="${oggetto ? "Lavora su questo oggetto" : "Lavora su questo nodo"}"><i class="sg-tinta" aria-hidden="true"></i><span>${scampa(chi)}</span><small data-sg-stato="${id}">${scampa(testoDelNodo(id))}</small></button>`
                + (oggetto ? "" : `<span class="sg-modo" role="group" aria-label="Come lo spieghi all'IA">`
                + `<button type="button" data-sg="modo" data-sg-nodo="${id}" data-modo="sagoma" aria-pressed="${modo === "sagoma"}" title="Disegna dov'è">Sagoma</button>`
                + `<button type="button" data-sg="modo" data-sg-nodo="${id}" data-modo="parole" aria-pressed="${modo === "parole"}" title="Le frasi dell'Albero spiegano all'IA cos'è">A parole</button>`
                + `</span>`)
                + `<button type="button" class="sg-sposta-tasto" data-sg="sposta" data-sg-nodo="${id}" aria-expanded="${sp.da === id}" title="Sposta le sagome di questo scatto su un altro nodo o oggetto, senza perderle">⇄</button>`
                + `</div>`;
        };
        const deiNodi = nodi.filter((x) => x.nodo > 0);
        const degliOggetti = nodi.filter((x) => x.nodo < 0);
        elenco.innerHTML = deiNodi.map(riga).join("")
            + (degliOggetti.length ? `<div class="sg-etichetta sg-oggetti-titolo">Oggetti</div>` + degliOggetti.map(riga).join("") : "")
            + disegnaIProposti();
        segnaLInsieme();
    }

    function disegnaIProposti() {
        const scelti = new Set(nodi.map((x) => x.nodo));
        pr.proposti = pr.proposti.filter((x) => !scelti.has(x.nodo_id));
        if (!pr.proposti.length) return "";
        return `<div class="sg-proposti"><div class="sg-etichetta">L'IA propone a parole</div>` + pr.proposti.map((voce) => {
            const chiede = pr.no === `p${voce.nodo_id}`;
            return `<div class="sg-proposto"><div class="sg-proposto-testo"><b>${scampa(voce.nome)}</b><small>${scampa(voce.perche || "")}</small></div>`
                + (chiede ? `<input type="text" class="sg-perche" id="sg-perche-p${voce.nodo_id}" maxlength="200" placeholder="Perché no? (facoltativo)" aria-label="Perché no">` : "")
                + `<span class="sg-fila"><button type="button" data-sg="proposto" data-sg-nodo="${voce.nodo_id}" data-giusta="1">Sì</button>`
                + `<button type="button" data-sg="proposto" data-sg-nodo="${voce.nodo_id}" data-giusta="0">${chiede ? "Conferma no" : "No"}</button></span></div>`;
        }).join("") + `</div>`;
    }

    function mostraIlModo() {
        if (!pannello) return;
        const aParole = modoDi(nodo) === "parole";
        $("sg-disegno").hidden = aParole;
        $("sg-parole").hidden = !aParole;
        velo.toggleAttribute("data-parole", aParole);
        $("sg-salva").closest(".sg-fila").hidden = aParole && !contaQui();
        if (aParole) {
            if (s.strumento !== "clic") scegliStrumento("clic");
            leggiLeParole(nodo);
        }
        disegnaINodi();
        disegnaStriscia();
        ridisegna();
    }

    function rileggiLeParole() {
        parole.clear();
        if (modoDi(nodo) === "parole") leggiLeParole(nodo);
        else disegnaINodi();
    }

    async function leggiLeParole(id) {
        const scatola = $("sg-parole");
        const numero = ++pr.caricando;
        if (!parole.has(id)) {
            scatola.innerHTML = `<p class="sg-aiuto tenue">L'IA legge le tue frasi…</p>`;
            try {
                const dati = await chiedi(`/api/parole/${scatto}/${id}`);
                if (!s.vivo) return;
                parole.set(id, dati);
            } catch (errore) {
                if (s.vivo && numero === pr.caricando) scatola.innerHTML = `<p class="sg-aiuto male">${scampa(errore.message)}</p>`;
                return;
            }
        }
        if (numero !== pr.caricando || id !== nodo || modoDi(nodo) !== "parole") return;
        metteISegni();
        disegnaLeParole();
        $("sg-salva").closest(".sg-fila").hidden = !contaQui();
        segnaGliStati();
        disegnaStriscia();
    }

    function metteISegni() {
        const dati = parole.get(nodo);
        pr.segni = [];
        if (!s.video || !dati || !dati.volte || dati.volte.stato !== "contate") return;
        const salvati = dati.risposta && Array.isArray(dati.risposta.segni) ? dati.risposta.segni : null;
        const istanti = salvati && salvati.length === (dati.risposta.volte ?? -1) ? salvati : dati.volte.istanti_ms;
        const usati = new Set();
        istanti.forEach((ms) => {
            const f = fotogrammaVicino(ms);
            if (!usati.has(f)) { usati.add(f); pr.segni.push(f); }
        });
        pr.segni.sort((a, b) => a - b);
    }

    function fotogrammaVicino(ms) {
        const inizio = s.video.inizio || 0;
        let meglio = 0;
        s.video.istanti.forEach((t, i) => { if (Math.abs(inizio + t - ms) < Math.abs(inizio + s.video.istanti[meglio] - ms)) meglio = i; });
        return meglio;
    }

    function msDi(f) {
        return Math.round((s.video.inizio || 0) + (s.video.istanti[f] || 0));
    }

    function orario(ms) {
        const secondi = Math.max(0, Math.round(ms / 1000));
        return `${Math.floor(secondi / 60)}:${String(secondi % 60).padStart(2, "0")}`;
    }

    const DUBBI = {
        buchi: "per un po' la persona non si vede",
        piedi_fuori: "i piedi escono dal quadro: conto dalla testa",
        quasi_salti: "ci sono movimenti quasi da salto",
        salti_deboli: "qualche salto è basso",
    };

    function disegnaLeParole() {
        const scatola = $("sg-parole");
        const dati = parole.get(nodo);
        if (!dati) return;
        const piede = `<p class="sg-frasi tenue">${dati.frasi} ${dati.frasi === 1 ? "frase" : "frasi"}, ${dati.frasi_contro} «Non è…» · si cambiano nell'Albero</p>`;
        if (dati.stato === "senza_frasi") {
            scatola.innerHTML = `<div class="sg-etichetta">A parole</div><p class="sg-aiuto">Questo nodo non ha ancora frasi. Scrivile nell'Albero: apri il nodo, linguetta «Frasi». Intanto puoi disegnare la sagoma.</p>${piede}`;
            return;
        }
        if (dati.stato === "senza_modello") {
            scatola.innerHTML = `<div class="sg-etichetta">A parole</div><p class="sg-aiuto">Manca il modello che legge le frasi: si prepara da Intelligenza.</p>${piede}`;
            return;
        }
        if (dati.stato === "senza_impronte") {
            scatola.innerHTML = `<div class="sg-etichetta">A parole</div><p class="sg-aiuto">L'IA non ha ancora letto questo scatto: lo farà nel prossimo giro di Intelligenza.</p>${piede}`;
            return;
        }
        const volte = dati.volte;
        const contate = volte && volte.stato === "contate";
        const quante = contate ? pr.segni.length : null;
        let titolo;
        if (contate) {
            const figlio = figlioPer(dati, quante);
            titolo = `${scampa(nome)} › ${figlio ? scampa(figlio) : quante} <span class="tenue">· ${quante} ${quante === 1 ? "volta contata" : "volte contate"}</span>`;
        } else titolo = dati.propone ? `Sì: ${scampa(nome)}` : `Non vedo ${scampa(nome)}`;
        const perche = [`Somiglia alla tua frase «${scampa(dati.frase)}».`];
        if (dati.frase_contro) perche.push(`Ma somiglia anche al tuo «Non è…» «${scampa(dati.frase_contro)}».`);
        if (dati.incerta) perche.push(dati.imparata ? "È vicina al confine fra sì e no: controlla." : "Non ho ancora abbastanza risposte tue per fidarmi: dimmi se è giusta.");
        const avvisi = [];
        if (contate && volte.dubbi && volte.dubbi.length) avvisi.push(`Controlla: ${volte.dubbi.map((d) => DUBBI[d] || d).join(", ")}.`);
        if (dati.persone > 1) avvisi.push(`Nel video ci sono ${dati.persone} persone: conto quella con la sagoma di questo nodo.`);
        if (dati.conta_le_volte && s.video && !contate) {
            avvisi.push(volte && volte.stato === "troppo_corto" ? "La persona si vede per troppo poco tempo per contare."
                : insieme() ? "Per contare: clicca sulla persona nel video, premi «Salva sagoma» e poi «Segui». L'IA la segue e conta."
                    : "Per contare: clicca sulla persona nel video e premi «Salva sagoma». L'IA la segue e conta.");
        }
        const risposta = dati.risposta;
        const giaDetto = risposta ? `<p class="sg-detto">Hai già risposto: ${risposta.giusta ? (risposta.volte !== null && risposta.volte !== undefined ? `sì, ${risposta.volte}` : "sì") : "no"}. Puoi cambiare.</p>` : "";
        const chiede = pr.no === `n${nodo}`;
        let bottoni;
        if (contate) {
            const meno = quante > 0 ? `<button type="button" data-sg="rispondi" data-giusta="1" data-volte="${quante - 1}">Sono ${quante - 1}</button>` : "";
            bottoni = `<div class="sg-fila sg-risposte"><button type="button" class="primario" data-sg="rispondi" data-giusta="1" data-volte="${quante}">Sì ${quante}</button>${meno}<button type="button" data-sg="rispondi" data-giusta="1" data-volte="${quante + 1}">Sono ${quante + 1}</button></div>`
                + `<p class="sg-aiuto tenue">I segni ▼ sulla striscia sono le volte: trascinali se sono fuori posto.</p>`;
        } else {
            bottoni = `<div class="sg-fila sg-risposte"><button type="button" class="primario" data-sg="rispondi" data-giusta="1">Sì, c'è</button></div>`;
        }
        bottoni += chiede
            ? `<input type="text" class="sg-perche" id="sg-perche-n${nodo}" maxlength="200" placeholder="Perché no? (facoltativo, diventa un «Non è…»)" aria-label="Perché no"><div class="sg-fila"><button type="button" data-sg="rispondi" data-giusta="0">Conferma: non c'è</button></div>`
            : `<div class="sg-fila"><button type="button" data-sg="di-no" data-sg-nodo="n${nodo}">No, non c'è</button></div>`;
        scatola.innerHTML = `<div class="sg-etichetta">La proposta per questo nodo</div>`
            + `<p class="sg-proposta">${titolo}</p>`
            + `<p class="sg-aiuto">${perche.join(" ")}</p>`
            + avvisi.map((testo) => `<p class="sg-avviso">${scampa(testo)}</p>`).join("")
            + giaDetto + bottoni + piede;
        const campo = scatola.querySelector(".sg-perche");
        if (campo) campo.focus();
    }

    function figlioPer(dati, quante) {
        const contati = (dati.figli || []).filter((x) => x.volte);
        const dentro = contati.filter((x) => entro(x.volte, quante));
        if (!dentro.length) return "";
        dentro.sort((a, b) => larghezza(a.volte) - larghezza(b.volte));
        return dentro[0].nome;
    }

    function entro(volte, n) {
        const fisso = /^(\d+)$/.exec(volte);
        if (fisso) return Number(fisso[1]) === n;
        const oPiu = /^(\d+) o più$/.exec(volte);
        if (oPiu) return n >= Number(oPiu[1]);
        const fra = /^da (\d+) a (\d+)$/.exec(volte);
        return !!fra && n >= Number(fra[1]) && n <= Number(fra[2]);
    }

    function larghezza(volte) {
        const fra = /^da (\d+) a (\d+)$/.exec(volte);
        if (fra) return Number(fra[2]) - Number(fra[1]);
        return /o più$/.test(volte) ? Number.MAX_SAFE_INTEGER : 0;
    }

    function chiediIlPercheNo(chi) {
        pr.no = chi;
        if (chi.startsWith("n")) disegnaLeParole();
        else disegnaINodi();
    }

    async function rispondiAParole(b) {
        const dati = parole.get(nodo);
        if (!dati) return;
        const giusta = b.dataset.giusta === "1";
        const corpo = { giusta };
        const contate = dati.volte && dati.volte.stato === "contate";
        if (giusta && b.dataset.volte !== undefined) {
            corpo.volte_giuste = Number(b.dataset.volte);
            corpo.volte_ia = dati.volte.volte;
            if (pr.segni.length === corpo.volte_giuste) corpo.segni = pr.segni.map(msDi);
        } else if (contate) corpo.volte_ia = dati.volte.volte;
        if (!giusta) {
            const campo = $(`sg-perche-n${nodo}`);
            if (campo && campo.value.trim()) corpo.perche_no = campo.value.trim();
        }
        const id = nodo;
        b.disabled = true;
        try {
            const fatto = await chiedi(`/api/parole/${scatto}/${id}/risposta`, json(corpo));
            if (!s.vivo) return;
            pr.no = null;
            if (fatto.figlio && quandoEtichetta) quandoEtichetta(fatto.figlio);
            parole.delete(id);
            scrivi(giusta ? (fatto.figlio ? "Grazie: messo anche il nodo con il numero giusto in Tipologia." : "Grazie: l'IA impara dalla tua risposta.")
                : "Grazie: l'IA impara dal tuo no.");
            if (id === nodo) leggiLeParole(id);
        } catch (errore) {
            b.disabled = false;
            scrivi(errore.message, true);
        }
    }

    async function rispondiAlProposto(b) {
        const id = Number(b.dataset.sgNodo);
        const voce = pr.proposti.find((x) => x.nodo_id === id);
        if (!voce) return;
        const giusta = b.dataset.giusta === "1";
        if (!giusta && pr.no !== `p${id}`) { chiediIlPercheNo(`p${id}`); return; }
        const corpo = { giusta };
        const campo = $(`sg-perche-p${id}`);
        if (!giusta && campo && campo.value.trim()) corpo.perche_no = campo.value.trim();
        b.disabled = true;
        try {
            await chiedi(`/api/parole/${scatto}/${id}/risposta`, json(corpo));
            if (!s.vivo) return;
            pr.no = null;
            pr.proposti = pr.proposti.filter((x) => x.nodo_id !== id);
            if (giusta) {
                if (quandoEtichetta) quandoEtichetta(id);
                nodi = [...nodi, { nodo: id, nome: voce.nome, idea: true }];
                s.multi.colori.set(id, coloreLibero());
                s.multi.scelti = [...s.multi.scelti, id];
                if (!MODI_RICORDATI.has(id)) MODI_RICORDATI.set(id, "parole");
                scrivi(`Messo ${voce.nome} in Tipologia.`);
            } else scrivi("Grazie: l'IA impara dal tuo no.");
            disegnaINodi();
        } catch (errore) {
            b.disabled = false;
            scrivi(errore.message, true);
        }
    }

    function disegnaISegni() {
        const fila = $("sg-segni");
        if (!fila) return;
        const accesi = segniAccesi();
        fila.hidden = !accesi;
        if (!accesi) { fila.innerHTML = ""; return; }
        fila.innerHTML = pr.segni.map((f, i) => `<button type="button" class="sg-segno${f === s.fotogramma ? " qui" : ""}" data-sg="segno" data-fg="${f}" title="Vai a questa volta">${i + 1}ª · ${orario(msDi(f))}</button>`).join("");
    }

    if (pannello && video) {
        const striscia = $("sg-striscia");
        striscia.addEventListener("pointerdown", (evento) => {
            const cella = evento.target.closest(".sg-fg.segno");
            if (!cella || !segniAccesi() || evento.button !== 0) return;
            evento.preventDefault();
            const f = Number(cella.dataset.fg);
            pr.trascina = { quale: pr.segni.indexOf(f), da: f, mosso: false };
            striscia.setPointerCapture(evento.pointerId);
        });
        striscia.addEventListener("pointermove", (evento) => {
            const t = pr.trascina;
            if (!t) return;
            const r = striscia.getBoundingClientRect();
            const sotto = document.elementFromPoint(Math.min(r.right - 1, Math.max(r.left + 1, evento.clientX)), r.top + r.height / 2);
            const cella = sotto && sotto.closest(".sg-fg");
            if (!cella) return;
            const f = Number(cella.dataset.fg);
            if (f === pr.segni[t.quale] || pr.segni.includes(f)) return;
            pr.segni[t.quale] = f;
            t.mosso = true;
            disegnaStriscia();
        });
        const lascia = () => {
            const t = pr.trascina;
            if (!t) return;
            pr.trascina = null;
            const f = pr.segni[t.quale];
            pr.segni.sort((a, b) => a - b);
            if (t.mosso) { disegnaLeParole(); scrivi("Segno spostato: premi «Sì» per salvare le volte."); }
            vaiA(f);
        };
        striscia.addEventListener("pointerup", lascia);
        striscia.addEventListener("pointercancel", lascia);
    }

    if (passaggio) {
        tieniQuellaDiPrima();
        const striscia = $(video ? "sg-striscia" : "sg-live-striscia");
        striscia.innerHTML = passaggio.striscia;
        striscia.inert = true;
        striscia.querySelectorAll(".qui").forEach((x) => x.classList.remove("qui"));
    }
    if (live === "foto") {
        $("sg-live-striscia").addEventListener("pointerdown", (evento) => {
            const cella = evento.target.closest("[data-fg]");
            if (cella) prendiIlFotogramma(Number(cella.dataset.fg));
        });
    }

    if (video) {
        immagine.addEventListener("error", () => { sfumaQuellaDiPrima(); scrivi("Questo fotogramma non si legge.", true); });
        if (pannello) mostraIlModo();
        preparaIlVideo();
        return { chiudi };
    }

    immagine.addEventListener("load", async () => {
        const naturale = [immagine.naturalWidth, immagine.naturalHeight];
        impagina();
        setTimeout(sfumaQuellaDiPrima, ASPETTA_LA_FIGURA_MS);
        let [larga, alta] = naturale;
        try {
            const vera = await guarda();
            if (!s.vivo) return;
            [larga, alta] = [vera.larghezza, vera.altezza];
        } catch (errore) {
            if (!s.vivo) return;
            if (!s.tolta) scrivi(`${errore.message} Il pennello e il contorno funzionano lo stesso.`, true);
        }
        const k = Math.min(1, LATO_DI_LAVORO / Math.max(larga, alta));
        s.griglia = [Math.max(1, Math.round(larga * k)), Math.max(1, Math.round(alta * k))];
        if (sagoma) {
            const quale = sagoma;
            const numero = s.caricando;
            const superata = () => sagoma !== quale || numero !== s.caricando;
            try {
                const img = soloIlBianco(await carica(`/api/sagome/${quale.id}/maschera?v=${encodeURIComponent(quale.cambiata_il || quale.id)}`));
                if (!s.vivo) return;
                if (superata()) { ridisegna(); sfumaQuellaDiPrima(); preparaLaLive(); return; }
                const [gl, ga] = s.griglia;
                s.base = { img, come: sagoma.come, x: sagoma.x * gl, y: sagoma.y * ga, w: sagoma.w * gl, h: sagoma.h * ga };
                if (!stato.textContent) scrivi("Questa è la sagoma salvata: correggila o togli.");
            } catch (errore) {
                if (!s.vivo) return;
                if (!superata()) scrivi("Non riesco a leggere la sagoma salvata.", true);
            }
        } else if (!stato.textContent && modoDi(nodo) !== "parole") {
            scrivi("Clicca sulla cosa: SAM la contorna. Se sbaglia, usa il pennello o il contorno.");
        }
        ridisegna();
        sfumaQuellaDiPrima();
        preparaLaLive();
    }, { once: true });
    if (pannello) mostraIlModo();
    immagine.addEventListener("error", () => { sfumaQuellaDiPrima(); scrivi("La foto non si legge.", true); }, { once: true });
    immagine.src = `/immagine/${foto}?lato=1600`;
    return { chiudi };
}
