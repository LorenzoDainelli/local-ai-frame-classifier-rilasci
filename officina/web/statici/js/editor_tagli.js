import { chiedi, manda } from "/statici/js/comune.js";
import { quale, usaZona } from "/statici/js/tasti.js";
import { videoCheSiVede } from "/statici/js/video_che_si_vede.js";
import { chiediPrimaDiUscire } from "/statici/js/esci_senza_salvare.js";
import { montaNellaPagina } from "/statici/js/ritocca_video.js";

usaZona("taglia");

const pagina = document.getElementById("tg-pagina");
const scattoId = Number(pagina.dataset.scatto);
const fileId = Number(pagina.dataset.file || 0);
const siTaglia = !fileId || "siTaglia" in pagina.dataset;
const unione = pagina.dataset.unione ? pagina.dataset.unione.split(",").map(Number) : null;
const $ = (id) => document.getElementById(id);
const video = $("tg-video");
const SCARTO = 1e-6;
const UGUALE = 0.002;
const ZOOM_MINIMO = 10;
const VICINO_PX = 7;
const ALTEZZA_IMMAGINI = 54;
const DISSOLVENZA = 1.0;
const MARGINE = 0.25;

let mappa = null;
let punti = [];
let fini = [];
let pezzi = [];
let aperto = null;
let scelto = -1;
let vel = 0;
let guarda = false;
let salvati = "";
let copre = null;
let accettate = [];
let tenuto = null;
let picchi = null;
let lavora = false;
let ultimoDisegno = -1;
let ultimoPasso = 0;
let trascino = null;
let sfumate = [];
let incrocio = null;
const ombra = document.createElement("video");
ombra.id = "tg-ombra";
ombra.className = "tg-ombra";
ombra.playsInline = true;
ombra.preload = "auto";
ombra.setAttribute("aria-hidden", "true");
video.after(ombra);
const vista = { da: 0, larga: 1 };
const prima = [];
const dopo = [];
const FOTOGRAMMI = ["taglia.fotogramma_dopo", "taglia.fotogramma_prima"];
const uscita = chiediPrimaDiUscire({
    siPerde, velo: $("tg-velo-esci"), testo: $("tg-esci-testo"), resta: $("tg-resta"), esci: $("tg-esci-davvero"),
    casa: () => $("tg-indietro").href, primaDiAndare: buttaLeScelte,
});

const due = (n) => String(n).padStart(2, "0");

function orologio(s, conCentesimi) {
    const tutti = Math.max(0, s || 0);
    const h = Math.floor(tutti / 3600);
    const m = Math.floor((tutti % 3600) / 60);
    const q = Math.floor(tutti % 60);
    const base = `${due(h)}:${due(m)}:${due(q)}`;
    return conCentesimi ? `${base}.${due(Math.floor((tutti % 1) * 100))}` : base;
}

function breve(s) {
    const tutti = Math.round(Math.max(0, s || 0));
    return tutti >= 3600 ? orologio(tutti) : `${Math.floor(tutti / 60)}:${due(tutti % 60)}`;
}

function primoNonMinore(elenco, valore) {
    let basso = 0;
    let alto = elenco.length;
    while (basso < alto) {
        const mezzo = (basso + alto) >> 1;
        if (elenco[mezzo] < valore) basso = mezzo + 1;
        else alto = mezzo;
    }
    return basso;
}

function chiaveSotto(x) {
    const dove = primoNonMinore(punti, x + SCARTO + 1e-9);
    return dove > 0 ? punti[dove - 1] : 0;
}

function chiaveSopra(x) {
    const dove = primoNonMinore(fini, x - SCARTO);
    return dove < fini.length ? fini[dove] : mappa.durata;
}

const adesso = () => video.currentTime || 0;
const durata = () => (mappa ? mappa.durata : 1);
const larghezza = () => $("tg-prendi").getBoundingClientRect().width || 1;
const aPerc = (s) => ((s - vista.da) / vista.larga) * 100;
const daX = (x) => vista.da + (x / larghezza()) * vista.larga;
const uguali = (x, y) => x.length === y.length && x.every((p, i) => Math.abs(p[0] - y[i][0]) <= UGUALE && Math.abs(p[1] - y[i][1]) <= UGUALE);
const comeCoppie = () => pezzi.map((p) => [p.a, p.b]);
const comeSono = () => JSON.stringify([pezzi, sfumate]);
const tuttoIlVideo = () => pezzi.length === 1 && pezzi[0].a <= SCARTO && pezzi[0].b >= durata() - SCARTO;
const siTagliaDavvero = () => pezzi.length > 0 && !tuttoIlVideo();
const quanteParti = () => (copre ? copre.comeVa().quante : 0);
const passoDiOra = () => JSON.stringify({ pezzi, parti: copre ? copre.fotografia() : [] });

function siPerde() {
    if (!mappa || lavora) return "";
    const tagli = comeSono() !== salvati;
    if (unione) return tagli ? "Perdi i cambiamenti a questa unione." : "";
    const parti = copre ? copre.nonSalvate() : 0;
    const restano = (mappa.ricordati || []).length ? " Restano ricordati quelli dell'ultimo salvataggio." : "";
    const quali = parti === 1 ? "la parte da coprire che hai scelto" : `le ${parti} parti da coprire che hai scelto`;
    if (tagli && parti) return `Perdi i pezzi cambiati e ${quali}.${restano}`;
    if (tagli) return `Perdi i pezzi che hai scelto e non hai salvato.${restano}`;
    if (parti) return `Perdi ${quali}: il video resta com'è.`;
    return "";
}

function dici(testo) {
    $("tg-errore").classList.remove("tg-fatto");
    $("tg-errore").textContent = testo || "";
    $("tg-errore").hidden = !testo;
}

function nomeCon(numero) {
    return `${mappa.radice} (${numero})${mappa.estensione}`;
}

function giaFatto(genere, coppie) {
    const mie = genere === "pezzo" ? [] : dissolte();
    return (mappa.tagli || []).find((t) => t.genere === genere && uguali(t.pezzi, coppie)
        && JSON.stringify(t.dissolvenze || []) === JSON.stringify(mie)) || null;
}

function dissolte() {
    if (!mappa || pezzi.length < 2) return [];
    const scelte = giunte().map((g) => g.sfuma);
    return scelte.some(Boolean) ? scelte : [];
}

function uscite(come) {
    const coppie = comeCoppie();
    if (unione) return [{ genere: "unione", pezzi: coppie }];
    if (coppie.length === 1) return [{ genere: "pezzo", pezzi: coppie }];
    const fuori = [];
    if (come !== "unico") coppie.forEach((c) => fuori.push({ genere: "pezzo", pezzi: [c] }));
    if (come !== "separati") fuori.push({ genere: "unico", pezzi: coppie });
    return fuori;
}

function segmenti() {
    const confini = unione ? (mappa.fonti || []).slice(0, -1).map((f) => f.a) : [];
    const fuori = [];
    for (const p of pezzi) {
        let da = p.a;
        for (const b of confini) {
            if (b > da + SCARTO && b < p.b - SCARTO) {
                fuori.push({ a: da, b });
                da = b;
            }
        }
        fuori.push({ a: da, b: p.b });
    }
    return fuori;
}

function stessaGiunta(x, y) {
    return Math.abs(x.fine - y.fine) <= UGUALE && Math.abs(x.inizio - y.inizio) <= UGUALE;
}

function giunte() {
    const parti = segmenti();
    const fuori = [];
    for (let k = 0; k + 1 < parti.length; k += 1) {
        const giunta = { fine: parti[k].b, inizio: parti[k + 1].a, prima: k };
        giunta.sfuma = sfumate.some((s) => stessaGiunta(s, giunta));
        fuori.push(giunta);
    }
    const passo = mappa && mappa.passo > 0 ? mappa.passo : 1 / 30;
    fuori.forEach((giunta, k) => {
        if (!giunta.sfuma) return;
        const lungo = (parte) => parte.b - parte.a;
        const lati = (indice) => (indice > 0 && fuori[indice - 1].sfuma ? 1 : 0) + (indice < fuori.length && fuori[indice] && fuori[indice].sfuma ? 1 : 0);
        const prima = (lungo(parti[k]) - MARGINE) / Math.max(1, lati(k));
        const dopo = (lungo(parti[k + 1]) - MARGINE) / Math.max(1, lati(k + 1));
        giunta.d = Math.min(DISSOLVENZA, prima, dopo);
        giunta.corto = giunta.d < 2 * passo;
        giunta.ricompressi = giunta.corto ? 0
            : giunta.fine - chiaveSotto(giunta.fine - giunta.d) + chiaveSopra(giunta.inizio + giunta.d) - giunta.inizio - giunta.d;
    });
    return fuori;
}

function sfumateDaMandare() {
    return giunte().filter((g) => g.sfuma).map((g) => ({ fine: g.fine, inizio: g.inizio, dissolvenza: true }));
}

function scegliGiunta(giunta, sfuma) {
    sfumate = sfumate.filter((s) => !stessaGiunta(s, giunta));
    if (sfuma) sfumate.push({ fine: giunta.fine, inizio: giunta.inizio });
    tutto();
}

function interruttore(giunta, numero) {
    const fuori = document.createElement("div");
    fuori.className = "tg-giunta";
    const gruppo = document.createElement("div");
    gruppo.className = "tg-mini";
    gruppo.setAttribute("role", "group");
    gruppo.setAttribute("aria-label", `Unione ${numero}`);
    for (const [valore, testo] of [[false, "Stacco netto"], [true, "Dissolvenza"]]) {
        const tasto = document.createElement("button");
        tasto.type = "button";
        tasto.textContent = testo;
        if (valore) tasto.className = "tg-sfuma";
        tasto.setAttribute("aria-pressed", String(giunta.sfuma === valore));
        tasto.addEventListener("click", (evento) => {
            evento.stopPropagation();
            scegliGiunta(giunta, valore);
        });
        gruppo.append(tasto);
    }
    fuori.append(gruppo);
    if (giunta.sfuma) {
        const costo = document.createElement("span");
        costo.className = giunta.corto ? "tg-costo tg-corto" : "tg-costo";
        costo.textContent = giunta.corto
            ? "Pezzo troppo corto per la dissolvenza: qui resta lo stacco netto."
            : `dissolvenza di ${decimale(giunta.d)} s · si ricomprimono circa ${decimale(giunta.ricompressi)} s`;
        fuori.append(costo);
    }
    return fuori;
}

function decimale(s) {
    return (Math.round(s * 100) / 100).toLocaleString("it-IT", { minimumFractionDigits: 1, maximumFractionDigits: 2 });
}

function ricorda() {
    prima.push(passoDiOra());
    if (prima.length > 200) prima.shift();
    dopo.length = 0;
}

function scartaUguale() {
    if (prima.length && prima[prima.length - 1] === passoDiOra()) prima.pop();
    disegnaTasti();
}

function rimettiIlPasso(scritto) {
    const passo = JSON.parse(scritto);
    pezzi = passo.pezzi;
    scelto = Math.min(scelto, pezzi.length - 1);
    copre?.rimetti(passo.parti);
    tutto();
}

function ordina() {
    pezzi.sort((x, y) => x.a - y.a);
    const uniti = [];
    for (const p of pezzi) {
        const ultimo = uniti[uniti.length - 1];
        if (ultimo && p.a <= ultimo.b + SCARTO) ultimo.b = Math.max(ultimo.b, p.b);
        else uniti.push({ a: p.a, b: p.b });
    }
    pezzi = uniti;
    scelto = Math.min(scelto, pezzi.length - 1);
}

function centra() {
    const t = adesso();
    if (t < vista.da || t > vista.da + vista.larga) {
        vista.da = Math.max(0, Math.min(durata() - vista.larga, t - vista.larga / 2));
    }
}

function vaiA(secondi) {
    video.currentTime = Math.max(0, Math.min(durata(), secondi));
    centra();
    disegnaLinea();
}

function disegnaRighello() {
    const righello = $("tg-righello");
    const passi = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
    const quanti = Math.max(2, Math.floor(larghezza() / 90));
    const passo = passi.find((p) => vista.larga / p <= quanti) || 3600;
    const tacche = [];
    for (let s = Math.ceil(vista.da / passo) * passo; s <= vista.da + vista.larga; s += passo) {
        const tacca = document.createElement("span");
        tacca.style.left = `${aPerc(s)}%`;
        tacca.textContent = passo < 1 ? orologio(s, true) : vista.larga > 600 ? breve(s) : orologio(s);
        tacche.push(tacca);
    }
    righello.replaceChildren(...tacche);
}

function indirizzoFotogramma(secondi, istante, lato) {
    if (!unione) return `/fotogramma/${mappa.file}?istante=${istante}&lato=${lato}`;
    const fonte = mappa.fonti.find((f) => secondi < f.a) || mappa.fonti[mappa.fonti.length - 1];
    const locale = Math.max(0, Math.round((secondi - fonte.da) * 1000));
    return `/fotogramma/${fonte.file}?istante=${locale}&lato=${lato}`;
}

function disegnaImmagini() {
    const striscia = $("tg-fotogrammi");
    const proporzione = video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
    const larga = larghezza();
    const lato = Math.max(40, Math.round(ALTEZZA_IMMAGINI * proporzione));
    const passo = (vista.larga * lato) / larga;
    const daTenere = new Map();
    for (let k = Math.floor(vista.da / passo); k * passo < vista.da + vista.larga; k += 1) {
        const centro = Math.min(durata(), (k + 0.5) * passo);
        const istante = Math.round(centro * 1000);
        const indirizzo = indirizzoFotogramma(centro, istante, Math.max(96, lato * 2));
        let immagine = striscia.querySelector(`img[data-k="${k}"][data-passo="${passo.toFixed(6)}"]`);
        if (!immagine) {
            immagine = document.createElement("img");
            immagine.alt = "";
            immagine.decoding = "async";
            immagine.dataset.k = String(k);
            immagine.dataset.passo = passo.toFixed(6);
            immagine.src = indirizzo;
        }
        immagine.style.left = `${aPerc(k * passo)}%`;
        immagine.style.width = `${lato}px`;
        daTenere.set(immagine, true);
    }
    [...striscia.children].forEach((figlio) => { if (!daTenere.has(figlio)) figlio.remove(); });
    daTenere.forEach((_, immagine) => { if (!immagine.parentNode) striscia.append(immagine); });
}

function disegnaSuono() {
    const suono = $("tg-suono");
    if (picchi === null) { suono.replaceChildren(); return; }
    if (!picchi.length) {
        suono.innerHTML = '<span class="tg-muto">Senza suono</span>';
        return;
    }
    const quanti = Math.max(40, Math.min(600, Math.floor(larghezza() / 2)));
    const perSecondo = picchi.length / durata();
    let su = "";
    let giu = "";
    for (let i = 0; i <= quanti; i += 1) {
        const da = vista.da + (i / quanti) * vista.larga;
        const a = vista.da + ((i + 1) / quanti) * vista.larga;
        const primo = Math.max(0, Math.floor(da * perSecondo));
        const ultimo = Math.min(picchi.length, Math.max(primo + 1, Math.ceil(a * perSecondo)));
        let alto = 0;
        for (let j = primo; j < ultimo; j += 1) alto = Math.max(alto, picchi[j]);
        const x = ((i / quanti) * 1000).toFixed(1);
        const h = Math.max(0.4, alto * 16);
        su += `${i ? "L" : "M"}${x} ${(17 - h).toFixed(1)}`;
        giu = `L${x} ${(17 + h).toFixed(1)}${giu}`;
    }
    suono.innerHTML = `<svg viewBox="0 0 1000 34" preserveAspectRatio="none" aria-hidden="true"><path d="${su}${giu}Z"/></svg>`;
}

function disegnaChiavi() {
    const chiavi = $("tg-chiavi");
    const daQui = primoNonMinore(punti, vista.da);
    const finoA = primoNonMinore(punti, vista.da + vista.larga + SCARTO);
    const vicino = finoA - daQui <= Math.floor(larghezza() / 3);
    chiavi.classList.toggle("lontano", !vicino);
    if (!vicino) { chiavi.replaceChildren(); return; }
    const tacche = [];
    for (let i = daQui; i < finoA; i += 1) {
        const tacca = document.createElement("b");
        tacca.style.left = `${aPerc(punti[i])}%`;
        tacche.push(tacca);
    }
    chiavi.replaceChildren(...tacche);
}

function disegnaSegni() {
    const segni = $("tg-segni");
    const visti = (mappa.persone || []).filter((v) => v.istante >= vista.da && v.istante <= vista.da + vista.larga);
    segni.replaceChildren(...visti.map((v) => {
        const segno = document.createElement("b");
        segno.style.left = `${aPerc(v.istante)}%`;
        segno.title = `${v.nome} · ${orologio(v.istante)}`;
        return segno;
    }));
}

function disegnaCoperte() {
    const pista = $("tg-coperte");
    if (!pista) return;
    const parti = copre ? copre.tratti() : [];
    const tenuti = siTagliaDavvero() ? pezzi : [{ a: 0, b: durata() }];
    const alta = 100 / Math.max(1, parti.length);
    const segni = [];
    pista.hidden = !parti.length;
    $("tg-etic-coperte").hidden = !parti.length;
    pista.style.height = `${Math.max(14, Math.min(48, parti.length * 9))}px`;
    const metti = (classe, da, a, riga, titolo) => {
        if (a < vista.da || da > vista.da + vista.larga) return;
        const segno = document.createElement(classe === "tg-scelta-qui" ? "b" : "i");
        segno.className = classe;
        segno.style.left = `${aPerc(da)}%`;
        if (a > da) segno.style.width = `${Math.max(0.2, aPerc(a) - aPerc(da))}%`;
        segno.style.top = `${riga * alta}%`;
        segno.style.height = `${alta}%`;
        segno.title = titolo;
        segni.push(segno);
    };
    parti.forEach((parte, riga) => {
        const classe = `tg-coperto${parte.qui ? " qui" : ""}${parte.bloccata ? " gia" : ""}`;
        tenuti.forEach((p) => parte.tratti.forEach(([a, b]) => {
            const da = Math.max(a, p.a);
            const fino = Math.min(b, p.b);
            if (fino > da) metti(classe, da, fino, riga, parte.nome);
        }));
        parte.scelte.forEach((dove) => metti("tg-scelta-qui", dove, dove, riga, `${parte.nome}: scelta tua a ${orologio(dove)}`));
    });
    pista.replaceChildren(...segni);
}

function cambiateLeParti() {
    if (!mappa) return;
    disegnaCoperte();
    disegnaTotale();
    disegnaTasti();
    if (!$("tg-velo-salva").hidden) disegnaNomi();
}

function disegnaLinea() {
    if (!mappa) return;
    disegnaRighello();
    disegnaImmagini();
    disegnaSuono();
    disegnaChiavi();
    disegnaSegni();
    disegnaCoperte();
    $("tg-dove").textContent = vista.larga >= durata() - SCARTO ? "Tutto il video"
        : `${orologio(vista.da)} → ${orologio(vista.da + vista.larga)}`;
    disegnaSopra();
}

function disegnaSopra() {
    if (!mappa) return;
    const t = adesso();
    const sopra = $("tg-sopra");
    const fette = pezzi.map((p, i) => {
        const fetta = document.createElement("div");
        fetta.className = `tg-fetta${i === scelto ? " scelta" : ""}`;
        fetta.style.left = `${aPerc(p.a)}%`;
        fetta.style.width = `${Math.max(0.25, aPerc(p.b) - aPerc(p.a))}%`;
        const numero = document.createElement("em");
        numero.textContent = String(i + 1);
        fetta.append(numero);
        return fetta;
    });
    if (aperto !== null && t > aperto) {
        const fetta = document.createElement("div");
        fetta.className = "tg-fetta aperta";
        fetta.style.left = `${aPerc(aperto)}%`;
        fetta.style.width = `${aPerc(t) - aPerc(aperto)}%`;
        fette.push(fetta);
    }
    const testina = document.createElement("div");
    testina.className = "tg-testina";
    testina.style.left = `${aPerc(t)}%`;
    sopra.replaceChildren(...fette, testina);

    const panoramica = $("tg-panoramica");
    const dentro = pezzi.map((p) => {
        const segno = document.createElement("i");
        segno.className = "tg-p";
        segno.style.left = `${(p.a / durata()) * 100}%`;
        segno.style.width = `${Math.max(0.4, ((p.b - p.a) / durata()) * 100)}%`;
        return segno;
    });
    const riquadro = document.createElement("div");
    riquadro.className = "tg-vista";
    riquadro.style.left = `${(vista.da / durata()) * 100}%`;
    riquadro.style.width = `${Math.max(0.6, (vista.larga / durata()) * 100)}%`;
    const punto = document.createElement("i");
    punto.className = "tg-t";
    punto.style.left = `${(t / durata()) * 100}%`;
    panoramica.replaceChildren(...dentro, riquadro, punto);
    disegnaSchermo();
}

function disegnaSchermo() {
    const t = adesso();
    $("tg-tempo").textContent = orologio(t, true);
    const dentro = pezzi.findIndex((p) => t >= p.a && t < p.b);
    $("tg-pezzo-qui").hidden = dentro < 0;
    $("tg-pezzo-qui").textContent = dentro >= 0 ? `Pezzo ${dentro + 1}` : "";
    $("tg-modo").textContent = guarda ? "Guarda il risultato"
        : aperto !== null ? `Inizio messo a ${orologio(aperto)} · premi O` : "Video intero";
    $("tg-gira").textContent = vel ? "❚❚" : "▶";
    $("tg-vel").textContent = `${vel < 0 ? "◀ " : ""}${Math.abs(vel) || 1}×`;
}

function disegnaElenco() {
    const elenco = $("tg-elenco");
    if (!pezzi.length) {
        const vuoto = document.createElement("p");
        vuoto.className = "tenue piccolo";
        vuoto.textContent = "Nessun pezzo. Vai dove inizia, premi I; vai dove finisce, premi O.";
        elenco.replaceChildren(vuoto);
    } else {
        const tutteLeGiunte = pezzi.length > 1 || unione ? giunte() : [];
        const righe = pezzi.map((p, i) => {
            const riga = document.createElement("div");
            riga.className = `tg-pz${i === scelto ? " scelto" : ""}`;
            riga.dataset.pezzo = String(i);
            const numero = document.createElement("span");
            numero.className = "tg-n";
            numero.textContent = String(i + 1);
            const quando = document.createElement("span");
            quando.className = "tg-q";
            quando.textContent = `${orologio(p.a)} → ${orologio(p.b)}`;
            const via = document.createElement("button");
            via.type = "button";
            via.className = "tg-via";
            via.title = "Togli (Canc)";
            via.setAttribute("aria-label", `Togli il pezzo ${i + 1}`);
            via.textContent = "×";
            const quanto = document.createElement("small");
            quanto.textContent = breve(p.b - p.a);
            riga.append(numero, quando, via, quanto);
            const gia = giaFatto("pezzo", [[p.a, p.b]]);
            if (gia) {
                const segno = document.createElement("span");
                segno.className = "tg-gia";
                segno.textContent = `✓ già salvato: ${gia.nome || nomeCon(gia.numero)}`;
                riga.append(segno);
            }
            riga.addEventListener("click", (evento) => {
                if (evento.target.closest(".tg-via")) {
                    ricorda();
                    pezzi.splice(i, 1);
                    scelto = Math.min(scelto, pezzi.length - 1);
                    tutto();
                    return;
                }
                scelto = i;
                vaiA(p.a);
                tutto();
            });
            return riga;
        });
        const fuori = [];
        let numero = 0;
        pezzi.forEach((p, i) => {
            fuori.push(righe[i]);
            tutteLeGiunte.filter((g) => g.fine > p.a + SCARTO && g.fine <= p.b + SCARTO).forEach((giunta) => {
                numero += 1;
                fuori.push(interruttore(giunta, numero));
            });
        });
        elenco.replaceChildren(...fuori);
    }
    disegnaTotale();
    disegnaTasti();
    if (tuttoIlVideo() && !quanteParti()) dici("Il pezzo è tutto il video: non c'è niente da tagliare.");
}

function disegnaTotale() {
    const scelte = giunte().filter((g) => g.sfuma && !g.corto);
    const lunghezza = pezzi.reduce((somma, p) => somma + (p.b - p.a), 0) - scelte.reduce((s, g) => s + g.d, 0);
    $("tg-sicuro-testo").textContent = quanteParti()
        ? `Dove copri, il video si rifà alla qualità più alta.${pezzi.length ? " I tagli cadono sul punto di taglio vero più vicino, sempre allargando." : ""}`
        : scelte.length
        ? `Pezzi senza ricomprimere. Nel video ${unione ? "nuovo" : "unico"} si ricomprimono solo circa ${decimale(scelte.reduce((s, g) => s + g.ricompressi, 0))} s attorno ${scelte.length === 1 ? "alla dissolvenza" : `alle ${scelte.length} dissolvenze`}, alla qualità più alta: il resto resta identico.`
        : "Senza ricomprimere: nemmeno un bit perso. I tagli cadono sul punto di taglio vero più vicino, sempre allargando.";
    if (mappa && mappa.nell_archivio) $("tg-sicuro-testo").textContent += " Il video nuovo entra solo cifrato nell'Archivio sicuro: sul disco non resta niente in chiaro.";
    $("tg-totale").textContent = `${breve(lunghezza)} su ${breve(durata())}`;
}

function disegnaTasti() {
    $("tg-apri-salva").disabled = lavora || !(siTagliaDavvero() || quanteParti());
    $("tg-guarda").disabled = !pezzi.length;
    $("tg-annulla-mossa").disabled = !prima.length;
    $("tg-rifai-mossa").disabled = !dopo.length;
    uscita.cambiato();
}

function disegnaUltimo() {
    const box = $("tg-ultimo");
    const salvato = mappa && mappa.salvataggio;
    if (!salvato) { box.hidden = true; box.replaceChildren(); return; }
    box.hidden = false;
    const testo = document.createElement("span");
    const quando = new Date(salvato.fatto_il);
    const giorno = Number.isNaN(quando.getTime()) ? "" : ` il ${quando.toLocaleDateString("it-IT", { day: "numeric", month: "short" })}`;
    testo.textContent = `Ultimo salvataggio${giorno}: ${salvato.nomi.join(", ")}`;
    const comandi = document.createElement("span");
    comandi.className = "tg-comandi";
    const primo = (salvato.fatti || [])[0];
    if (primo) {
        const apri = document.createElement("a");
        apri.className = "tasto-comando nudo piccolo";
        apri.href = `/scatto/${primo}`;
        apri.textContent = "Apri";
        comandi.append(apri);
    }
    const annulla = document.createElement("button");
    annulla.type = "button";
    annulla.className = "tasto-comando nudo piccolo";
    annulla.id = "tg-annulla-salvataggio";
    annulla.textContent = "Annulla il salvataggio";
    annulla.addEventListener("click", () => annullaSalvataggio(salvato.id));
    comandi.append(annulla);
    const avvisi = (salvato.avvisi || []).map((riga) => {
        const avviso = document.createElement("span");
        avviso.className = "tg-avviso";
        avviso.textContent = riga;
        return avviso;
    });
    box.replaceChildren(testo, ...avvisi, comandi);
}

function tutto() {
    disegnaLinea();
    disegnaElenco();
}

function mettiInizio() {
    if (!mappa || !siTaglia) return;
    dici("");
    aperto = chiaveSotto(adesso());
    disegnaSopra();
}

function mettiFine() {
    if (!mappa || !siTaglia) return;
    if (aperto === null) {
        dici("Prima scegli dove comincia il pezzo: vai lì e premi I.");
        return;
    }
    const da = aperto;
    const a = chiaveSopra(adesso());
    if (a <= da + SCARTO) {
        dici("Qui il pezzo sarebbe vuoto: vai più avanti nel video.");
        return;
    }
    dici("");
    ricorda();
    pezzi.push({ a: da, b: a });
    ordina();
    scelto = pezzi.findIndex((p) => p.a <= da + SCARTO && p.b >= a - SCARTO);
    aperto = null;
    tutto();
}

function zoomA(larga, perno, disegna = disegnaLinea) {
    const s = daX(perno);
    const minimo = Math.min(durata(), ZOOM_MINIMO);
    const nuova = Math.max(minimo, Math.min(durata(), larga));
    vista.da = Math.max(0, Math.min(durata() - nuova, s - (perno / larghezza()) * nuova));
    vista.larga = nuova;
    const gradini = Math.log(durata() / minimo);
    $("tg-zoom").value = String(gradini > 0 ? Math.round((100 * Math.log(durata() / nuova)) / gradini) : 0);
    disegna();
}

let lineaPresto = 0;
function disegnaLineaPresto() {
    if (!lineaPresto) lineaPresto = requestAnimationFrame(() => { lineaPresto = 0; disegnaLinea(); });
}

function smettiDiIncrociare() {
    incrocio = null;
    if (!ombra.paused) ombra.pause();
    ombra.style.opacity = "0";
    video.volume = 1;
}

function incrocia(t) {
    const tutte = giunte();
    if (incrocio) {
        const x = Math.min(1, (t - incrocio.da) / incrocio.d);
        ombra.style.opacity = String(x);
        video.volume = Math.cos((x * Math.PI) / 2);
        ombra.volume = Math.sin((x * Math.PI) / 2);
        if (x >= 1 || t >= incrocio.fine - SCARTO) {
            video.currentTime = ombra.currentTime;
            smettiDiIncrociare();
        }
        return;
    }
    const giunta = tutte.find((g) => g.sfuma && !g.corto && t >= g.fine - g.d && t < g.fine - SCARTO);
    if (!giunta) return;
    incrocio = { da: giunta.fine - giunta.d, d: giunta.d, fine: giunta.fine };
    ombra.currentTime = giunta.inizio + (t - incrocio.da);
    ombra.playbackRate = vel;
    ombra.volume = 0;
    ombra.play().catch(() => {});
}

function ferma() {
    vel = 0;
    smettiDiIncrociare();
    if (!video.paused) video.pause();
    disegnaSchermo();
}

function gira(nuova) {
    vel = nuova;
    if (vel > 0) {
        video.playbackRate = vel;
        video.play().catch(() => {});
    } else if (!video.paused) {
        video.pause();
    }
    ultimoPasso = performance.now();
    disegnaSchermo();
}

function salta(verso) {
    ferma();
    const t = adesso();
    if (verso > 0) {
        const dove = primoNonMinore(fini, t + 0.01);
        vaiA(dove < fini.length ? fini[dove] : durata());
    } else {
        const dove = primoNonMinore(punti, t - 0.01);
        vaiA(dove > 0 ? punti[dove - 1] : 0);
    }
}

function fotogramma(verso) {
    ferma();
    const passo = mappa.passo > 0 ? mappa.passo : 1 / 30;
    vaiA(adesso() + verso * passo);
}

function annullaMossa() {
    if (!prima.length) return;
    dopo.push(passoDiOra());
    rimettiIlPasso(prima.pop());
}

function rifaiMossa() {
    if (!dopo.length) return;
    prima.push(passoDiOra());
    rimettiIlPasso(dopo.pop());
}

function guardaIlRisultato() {
    guarda = !guarda && pezzi.length > 0;
    $("tg-guarda").setAttribute("aria-pressed", String(guarda));
    if (guarda) {
        video.currentTime = pezzi[0].a;
        centra();
        gira(1);
    } else {
        ferma();
    }
    tutto();
}

function passo(ora) {
    if (mappa) {
        if (vel < 0) {
            const dt = (ora - ultimoPasso) / 1000;
            const t = Math.max(0, adesso() + dt * vel);
            if (!video.seeking) video.currentTime = t;
            if (t <= 0) ferma();
        }
        if (guarda && vel > 0) {
            incrocia(adesso());
            const t = adesso();
            const qui = pezzi.findIndex((p) => t >= p.a - SCARTO && t < p.b);
            if (qui < 0) {
                const prossimo = pezzi.find((p) => p.a > t);
                if (prossimo) video.currentTime = prossimo.a;
                else { guarda = false; $("tg-guarda").setAttribute("aria-pressed", "false"); ferma(); }
            }
        }
        const t = adesso();
        if (t !== ultimoDisegno) {
            if (vel) {
                if (t > vista.da + vista.larga) vista.da = Math.min(durata() - vista.larga, t - vista.larga * 0.1);
                if (t < vista.da) vista.da = Math.max(0, t - vista.larga * 0.9);
            }
            if (Math.floor(ora / 250) !== Math.floor(ultimoPasso / 250) || !vel) disegnaLinea();
            else disegnaSopra();
            ultimoDisegno = t;
        }
        copre?.sei(t * 1000, vel);
    }
    ultimoPasso = ora;
    requestAnimationFrame(passo);
}

function veloAperto() {
    return [...document.querySelectorAll(".tg-velo")].find((velo) => !velo.hidden) || null;
}

function chiudiVeli() {
    if (lavora) return;
    document.querySelectorAll(".tg-velo").forEach((velo) => { velo.hidden = true; });
}

function comeSalvo() {
    if (!unione && !siTagliaDavvero()) return "intero";
    return document.querySelector('input[name="tg-come"]:checked').value;
}

function aParole(nomi) {
    return nomi.length < 2 ? nomi.join("") : `${nomi.slice(0, -1).join(", ")} e ${nomi[nomi.length - 1]}`;
}

function cheAttenzione(come) {
    const va = copre ? copre.comeVa() : { quante: 0, seguono: [], ferme: [] };
    const inSospeso = va.daApprovare || (mappa.coperte || []).some((una) => una.stato !== "fatto");
    if (come === "intero") {
        return {
            titolo: "Finché non lo approvi, il video si vede scoperto",
            testo: "Il ritocco va in coda. Quando è pronto lo guardi e lo approvi in «Ritocco».",
        };
    }
    if (va.quante && va.cerca) return { ferma: true, titolo: "L'IA sta cercando la parte che hai cliccato", testo: "Un attimo, poi puoi salvare." };
    if (va.seguono.length) {
        return {
            ferma: true,
            titolo: `L'IA sta ancora seguendo ${aParole(va.seguono)}: ${va.percento}%`,
            testo: "Appena finisce puoi salvare.",
        };
    }
    if (va.ferme.length) {
        return {
            ferma: true,
            titolo: `L'IA non ha seguito fino in fondo ${aParole(va.ferme)}`,
            testo: "Torna indietro e premi «Segui» accanto al nome, oppure togli quella parte.",
        };
    }
    if (va.quante) {
        return {
            titolo: "Finché non li approvi, i video tagliati si vedono scoperti",
            testo: "I tagli nascono subito, i ritocchi vanno in coda. Quando sono pronti li guardi e li approvi in «Ritocco».",
        };
    }
    if (inSospeso) {
        return {
            titolo: "Qui ci sono parti coperte che non hai ancora approvato",
            testo: "Nei tagli si vedrebbero. Per averle coperte approva prima il ritocco.",
        };
    }
    return null;
}

function disegnaAttenzione(come) {
    const scatola = $("tg-attento");
    if (!scatola) return false;
    const attenzione = cheAttenzione(come);
    scatola.hidden = !attenzione;
    $("tg-attento-titolo").textContent = attenzione?.titolo || "";
    $("tg-attento-testo").textContent = attenzione?.testo || "";
    if (!quanteParti()) $("tg-attento-stima").textContent = "";
    $("tg-note-intero").hidden = come !== "intero";
    $("tg-note-tagli").hidden = come === "intero";
    return Boolean(attenzione?.ferma);
}

function disegnaNomi() {
    const come = comeSalvo();
    const aspetta = disegnaAttenzione(come);
    if (come === "intero") {
        const riga = document.createElement("span");
        riga.textContent = `${mappa.nome} · tutto il video, ${breve(durata())}`;
        $("tg-nomi").replaceChildren(riga);
        $("tg-salva").textContent = "Metti in coda";
        $("tg-salva").disabled = !quanteParti();
        return;
    }
    $("tg-salva").textContent = "Salva";
    const righe = [];
    const originale = document.createElement("span");
    originale.className = "tg-orig";
    originale.textContent = unione ? `${mappa.nome} · non si toccano` : `${mappa.nome} · l'originale, non si tocca`;
    righe.push(originale);
    let numero = mappa.prossimo;
    uscite(come).forEach((uscita) => {
        const riga = document.createElement("span");
        const sfumano = uscita.genere === "pezzo" ? [] : giunte().filter((g) => g.sfuma && !g.corto);
        const lunghezza = uscita.pezzi.reduce((s, p) => s + (p[1] - p[0]), 0) - sfumano.reduce((s, g) => s + g.d, 0);
        const gia = giaFatto(uscita.genere, uscita.pezzi);
        const nome = uscita.genere === "unico" ? "unico" : uscita.genere === "unione" ? "unione" : "";
        const tipo = nome ? `${nome}${sfumano.length ? " con dissolvenza" : ""} · ` : "";
        if (gia) {
            riga.className = "tg-gia-c";
            riga.textContent = `${gia.nome || nomeCon(gia.numero)} · ${tipo}${breve(lunghezza)} · c'è già, ${quanteParti() ? "si copre quello" : "non si rifà"}`;
        } else {
            riga.textContent = `${nomeCon(numero)} · ${tipo}${breve(lunghezza)}`;
            numero += 1;
        }
        righe.push(riga);
    });
    $("tg-nomi").replaceChildren(...righe);
    $("tg-salva").disabled = aspetta || (!quanteParti() && uscite(come).every((u) => giaFatto(u.genere, u.pezzi)));
}

function apriSalva() {
    if (lavora || !(siTagliaDavvero() || quanteParti())) return;
    ferma();
    accettate = [];
    const unPezzo = pezzi.length === 1;
    const conLeParti = !unione && quanteParti() > 0;
    $("tg-scelte-come").hidden = Boolean(unione) || !siTagliaDavvero() || (unPezzo && !conLeParti);
    if (!unione) preparaLeScelte(unPezzo, conLeParti);
    disegnaNomi();
    $("tg-velo-salva").hidden = false;
    $("tg-salva").focus();
}

function preparaLeScelte(unPezzo, conLeParti) {
    const radio = (valore) => document.querySelector(`input[name="tg-come"][value="${valore}"]`);
    $("tg-t-salva").textContent = siTagliaDavvero() ? "Come salvo i pezzi?" : "Copro il video intero?";
    $("tg-scelta-intero").hidden = !conLeParti;
    ["unico", "entrambi"].forEach((valore) => { radio(valore).closest("label").hidden = unPezzo && conLeParti; });
    if (unPezzo && conLeParti && !radio("intero").checked) radio("separati").checked = true;
    if (!conLeParti && radio("intero").checked) radio("entrambi").checked = true;
    $("tg-attento-stima").textContent = "";
    if (conLeParti) copre.stima().then((testo) => { $("tg-attento-stima").textContent = testo; }, () => {});
}

function togliLePartiDaiPassi() {
    [prima, dopo].forEach((passi) => {
        const senza = passi.map((scritto) => JSON.stringify({ ...JSON.parse(scritto), parti: [] }));
        const diversi = senza.filter((scritto, i) => scritto !== (senza[i + 1] ?? passoDiOra()));
        passi.splice(0, passi.length, ...diversi);
    });
}

async function copriIntero() {
    chiudiVeli();
    lavora = true;
    disegnaTasti();
    dici("");
    try {
        await copre.aspetta();
        await manda(`/api/ritocco-video/${fileId}/salva`, { parti: copre.daSalvare() });
        copre.messeInCoda();
        togliLePartiDaiPassi();
        dici("In coda. Finché non lo approvi in «Ritocco», il video si vede scoperto.");
        $("tg-errore").classList.add("tg-fatto");
    } catch (sbaglio) {
        dici(sbaglio.message);
    } finally {
        lavora = false;
        disegnaElenco();
    }
}

async function salva(sostituisci) {
    if (lavora) return;
    const come = comeSalvo();
    if (come === "intero") {
        await copriIntero();
        return;
    }
    chiudiVeli();
    lavora = true;
    $("tg-lavoro-testo").textContent = (come !== "separati" || unione) && sfumateDaMandare().length
        ? "Copio i pezzi così come sono e ricomprimo solo i secondi attorno alle dissolvenze, alla qualità più alta. Può volerci qualche minuto: non chiudere il programma."
        : "Copio i pezzi così come sono, senza ricomprimere. Non chiudere il programma.";
    $("tg-velo-lavoro").hidden = false;
    disegnaElenco();
    dici("");
    try {
        if (unione) {
            const fatta = await manda("/api/tagli/anteprima/salva", { scatti: unione, pezzi: comeCoppie(), giunte: sfumateDaMandare() });
            salvati = comeSono();
            window.location.href = fatta.indirizzo;
            return;
        }
        const corpo = { pezzi: comeCoppie(), come, sostituisci, giunte: come === "separati" ? [] : sfumateDaMandare() };
        if (quanteParti()) {
            await copre.aspetta();
            corpo.parti = copre.daSalvare();
            corpo.senza = accettate;
        }
        const esito = await manda(`/api/taglio/${scattoId}`, corpo);
        if (esito.chiedi_coperte) {
            lavora = false;
            $("tg-velo-lavoro").hidden = true;
            chiediDoveManca(esito.chiedi_coperte, sostituisci);
            return;
        }
        if (esito.chiedi) {
            lavora = false;
            $("tg-velo-lavoro").hidden = true;
            chiediDeiVecchi(esito.chiedi);
            return;
        }
        salvati = comeSono();
        if (corpo.parti) copre.salvate();
        await ricarica(false);
        const fatte = (esito.giunte || []).map((g, i) => (g.dissolvenza
            ? `Unione ${i + 1}: dissolvenza di ${decimale(g.secondi)} s, ricompressi ${decimale(g.ricompressi)} s attorno all'unione, alla qualità più alta.`
            : `Unione ${i + 1}: stacco netto, nemmeno un bit perso.`));
        if (fatte.some((riga) => riga.includes("dissolvenza"))) {
            dici(`${fatte.join(" ")} Il resto del video è identico all'originale.`);
            $("tg-errore").classList.add("tg-fatto");
        }
        if (esito.coperte?.quante) {
            dici(esito.coperte.quante === 1
                ? "Un ritocco è in coda. Finché non lo approvi in «Ritocco», il video tagliato si vede scoperto."
                : `${esito.coperte.quante} ritocchi sono in coda. Finché non li approvi in «Ritocco», i video tagliati si vedono scoperti.`);
            $("tg-errore").classList.add("tg-fatto");
        }
    } catch (sbaglio) {
        dici(sbaglio.message);
    } finally {
        lavora = false;
        $("tg-velo-lavoro").hidden = true;
        disegnaElenco();
    }
}

function chiediDoveManca(mancano, sostituisci) {
    const righe = mancano.map((una) => {
        const riga = document.createElement("span");
        const quale = pezzi.findIndex((p) => Math.abs(p.a - una.da) <= UGUALE && Math.abs(p.b - una.a) <= UGUALE);
        riga.textContent = `${copre.nomeDi(una.seguito)} · Pezzo ${quale + 1} · ${orologio(una.da)} → ${orologio(una.a)}`;
        return riga;
    });
    $("tg-mancano").replaceChildren(...righe);
    $("tg-salva-senza").onclick = () => {
        accettate = [...accettate, ...mancano];
        salva(sostituisci);
    };
    $("tg-vai-a-vedere").onclick = () => {
        chiudiVeli();
        vaiA(mancano[0].da);
    };
    $("tg-velo-manca").hidden = false;
    $("tg-vai-a-vedere").focus();
}

function chiediDeiVecchi(vecchi) {
    const righe = vecchi.map((vecchio) => {
        const riga = document.createElement("span");
        riga.textContent = `${vecchio.nome || nomeCon(vecchio.numero)}${vecchio.genere === "unico" ? " · l'unico" : ""}`;
        return riga;
    });
    $("tg-cambiati").replaceChildren(...righe);
    const numeri = vecchi.map((v) => (v.numero ? `(${v.numero})` : v.nome)).join(" e ");
    $("tg-sostituisci-nome").textContent = `Sostituisci ${numeri}`;
    $("tg-velo-cambiato").hidden = false;
    $("tg-salva-cambiato").focus();
}

async function annullaSalvataggio(salvataggioId) {
    if (lavora) return;
    lavora = true;
    dici("");
    try {
        const esito = await manda(`/api/taglio/salvataggi/${salvataggioId}/annulla`, {});
        await ricarica(true);
        const parti = [esito.tolti || !esito.ritocchi ? `Annullato: tolti ${esito.tolti} ${esito.tolti === 1 ? "taglio" : "tagli"}.` : "Annullato."];
        if (esito.ritocchi) parti.push("Tolti dalla coda anche i loro ritocchi.");
        copre?.dimenticaISalvataggi();
        if ((esito.rimessi || []).length) parti.push(`Rimessi: ${esito.rimessi.join(", ")}.`);
        (esito.avvisi || []).forEach((riga) => parti.push(riga));
        dici(parti.join(" "));
        $("tg-errore").classList.add("tg-fatto");
    } catch (sbaglio) {
        dici(sbaglio.message);
    } finally {
        lavora = false;
        disegnaElenco();
    }
}

async function ricarica(prendiIPezzi) {
    const nuova = await chiedi(`/api/taglio/${scattoId}`);
    mappa = { ...mappa, ...nuova };
    if (prendiIPezzi) {
        pezzi = (mappa.pezzi || []).map(([a, b]) => ({ a, b }));
        sfumate = (mappa.giunte || []).map((g) => ({ fine: g.fine, inizio: g.inizio }));
        prima.length = 0;
        dopo.length = 0;
        salvati = comeSono();
        scelto = pezzi.length ? 0 : -1;
    }
    disegnaUltimo();
    tutto();
}

async function caricaLOnda() {
    const quante = Math.max(500, Math.min(20000, Math.ceil(durata() * 20)));
    try {
        const risposta = await chiedi(unione ? `/api/tagli/anteprima/${mappa.chiave}/onda?quante=${quante}` : `/api/taglio/${scattoId}/onda?quante=${quante}`);
        picchi = risposta.picchi || [];
    } catch (sbaglio) {
        picchi = [];
    }
    disegnaSuono();
}

async function senzaTagli() {
    video.src = `/originale/${fileId}`;
    videoCheSiVede(video, () => fileId);
    await new Promise((fatto) => {
        video.addEventListener("loadedmetadata", fatto, { once: true });
        video.addEventListener("error", fatto, { once: true });
    });
    const quanto = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 1;
    return { file: fileId, nome: "Video", durata: quanto, chiavi: [0], passo: 0, pezzi: [], giunte: [], tagli: [], persone: [], coperte: [] };
}

function montaLeCoperte() {
    if (!pagina.querySelector("[data-rv-tela]")) return;
    copre = montaNellaPagina({
        radice: pagina, fileId, video,
        adesso: () => adesso() * 1000,
        gira: () => vel !== 0,
        ferma,
        vaiA: (ms) => { ferma(); vaiA((ms + 1) / 1000); },
        ricorda, scartaUguale,
        cambiato: cambiateLeParti,
    });
    if (video.videoWidth) copre.misura(video.videoWidth, video.videoHeight);
    const gia = mappa.coperte || [];
    if (!gia.length) return;
    const sospese = gia.filter((una) => una.stato !== "fatto").length;
    $("tg-gia-coperte").textContent = (gia.length === 1 ? "Qui c'è già una parte coperta" : `Qui ci sono già ${gia.length} parti coperte`)
        + (sospese ? `: ${sospese === gia.length ? "non ancora approvata" : `${sospese} non ancora approvate`}. La trovi in «Ritocco».` : ".");
    $("tg-gia-coperte").hidden = false;
}

async function prepara() {
    try {
        mappa = !siTaglia ? await senzaTagli() : unione ? await manda("/api/tagli/anteprima", { scatti: unione }) : await chiedi(`/api/taglio/${scattoId}`);
    } catch (sbaglio) {
        $("tg-stato").textContent = sbaglio.message;
        return;
    }
    punti = mappa.chiavi.filter((t) => t < mappa.durata);
    if (!punti.length) punti = [0];
    fini = [...new Set([...mappa.chiavi, mappa.durata])].sort((x, y) => x - y);
    pezzi = (mappa.pezzi || []).map(([a, b]) => ({ a, b }));
    sfumate = (mappa.giunte || []).map((g) => ({ fine: g.fine, inizio: g.inizio }));
    scelto = pezzi.length ? 0 : -1;
    salvati = comeSono();
    montaLeCoperte();
    vista.da = 0;
    vista.larga = mappa.durata;
    $("tg-chi").textContent = `${mappa.nome} · ${breve(mappa.durata)}`;
    $("tg-legenda").hidden = !(mappa.persone || []).length;
    if (siTaglia) video.src = unione ? `/anteprima-tagli/${mappa.chiave}` : `/originale/${mappa.file}`;
    ombra.src = video.src;
    videoCheSiVede(video, () => (mappa && !unione ? mappa.file : null), { poi: () => { ombra.src = video.src; } });
    disegnaUltimo();
    tutto();
    if (siTaglia) caricaLOnda();
    else $("tg-stato").hidden = video.readyState >= 1;
}

video.addEventListener("loadedmetadata", () => {
    if (!mappa) return;
    $("tg-stato").hidden = true;
    copre?.misura(video.videoWidth, video.videoHeight);
    disegnaLinea();
});
video.addEventListener("error", () => {
    if (!mappa || !video.getAttribute("src")) return;
    copre?.senzaVideo();
    $("tg-stato").hidden = false;
    $("tg-stato").textContent = unione
        ? "Questi video non si vedono qui. Puoi unirli lo stesso con «Unisci» nella pagina dei tagli."
        : "Questo video non si vede qui: torna allo scatto, premi «Preparane una copia che si vede» sotto il video e poi riapri Modifica.";
});
video.addEventListener("pause", () => { if (vel > 0) { vel = 0; disegnaSchermo(); } });
video.addEventListener("ended", () => { vel = 0; disegnaSchermo(); });
video.addEventListener("seeked", disegnaSopra);

$("tg-gira").addEventListener("click", () => gira(vel ? 0 : 1));
document.querySelectorAll("[data-salta]").forEach((tasto) => tasto.addEventListener("click", () => salta(Number(tasto.dataset.salta))));
$("tg-inizio").addEventListener("click", mettiInizio);
$("tg-fine").addEventListener("click", mettiFine);
$("tg-guarda").addEventListener("click", guardaIlRisultato);
$("tg-annulla-mossa").addEventListener("click", annullaMossa);
$("tg-rifai-mossa").addEventListener("click", rifaiMossa);
$("tg-apri-salva").addEventListener("click", apriSalva);
$("tg-salva").addEventListener("click", () => salva(null));
$("tg-salva-cambiato").addEventListener("click", () => {
    const scelta = document.querySelector('input[name="tg-vecchi"]:checked').value;
    salva(scelta === "si");
});
document.querySelectorAll("[data-tg-chiudi]").forEach((tasto) => tasto.addEventListener("click", chiudiVeli));
document.querySelectorAll('input[name="tg-come"]').forEach((scelta) => scelta.addEventListener("change", disegnaNomi));

document.addEventListener("keydown", (evento) => {
    if (!mappa) return;
    const velo = veloAperto();
    if (velo) {
        if (evento.key === "Escape") { evento.preventDefault(); chiudiVeli(); }
        else if (quale(evento, FOTOGRAMMI)) evento.preventDefault();
        return;
    }
    if (evento.target.closest?.("input:not([type=range]):not([type=radio]), textarea, select, [contenteditable]")) return;
    if (evento.target.closest?.("input[type=range], input[type=radio]") && evento.key !== " ") return;
    if (evento.key === "Escape") {
        evento.preventDefault();
        if (aperto !== null) { aperto = null; disegnaSopra(); }
        else window.location.href = $("tg-indietro").href;
        return;
    }
    const comando = quale(evento, [
        "taglia.annulla", "taglia.rifai", "taglia.gira", "taglia.inizio", "taglia.fine", "taglia.ferma",
        "taglia.avanti", "taglia.indietro", "taglia.salta_dopo", "taglia.salta_prima", "taglia.fotogramma_dopo",
        "taglia.fotogramma_prima", "taglia.togli_pezzo", "taglia.vedi_sotto", "taglia.finisci_parte",
    ]);
    if (!comando) return;
    if (comando === "taglia.finisci_parte") {
        if (!copre || evento.target.closest?.("button, a, summary")) return;
        copre.finisci();
    } else if (comando === "taglia.vedi_sotto") {
        if (!copre) return;
        if (!evento.repeat) { tenuto = evento.key.toLowerCase(); copre.vediSotto(true); }
    }
    if (comando === "taglia.annulla") annullaMossa();
    else if (comando === "taglia.rifai") rifaiMossa();
    else if (comando === "taglia.gira") gira(vel ? 0 : 1);
    else if (comando === "taglia.inizio") mettiInizio();
    else if (comando === "taglia.fine") mettiFine();
    else if (comando === "taglia.ferma") ferma();
    else if (comando === "taglia.avanti") gira(vel > 0 ? Math.min(8, vel * 2) : 1);
    else if (comando === "taglia.indietro") gira(vel < 0 ? Math.max(-8, vel * 2) : -1);
    else if (comando === "taglia.salta_dopo") salta(1);
    else if (comando === "taglia.salta_prima") salta(-1);
    else if (comando === "taglia.fotogramma_dopo") fotogramma(1);
    else if (comando === "taglia.fotogramma_prima") fotogramma(-1);
    else if (comando === "taglia.togli_pezzo") {
        if (!pezzi[scelto]) return;
        ricorda();
        pezzi.splice(scelto, 1);
        scelto = Math.min(scelto, pezzi.length - 1);
        tutto();
    }
    evento.preventDefault();
});

function lasciaDiVedere() {
    if (tenuto === null) return;
    tenuto = null;
    copre.vediSotto(false);
}
document.addEventListener("keyup", (evento) => { if (tenuto !== null && evento.key.toLowerCase() === tenuto) lasciaDiVedere(); });
window.addEventListener("blur", lasciaDiVedere);

$("tg-prendi").addEventListener("pointerdown", (evento) => {
    if (!mappa) return;
    const riquadro = $("tg-prendi").getBoundingClientRect();
    const s = daX(evento.clientX - riquadro.left);
    const soglia = (VICINO_PX / riquadro.width) * vista.larga;
    trascino = null;
    for (let i = 0; i < pezzi.length; i += 1) {
        if (Math.abs(pezzi[i].a - s) < soglia) { trascino = { i, lato: "a" }; break; }
        if (Math.abs(pezzi[i].b - s) < soglia) { trascino = { i, lato: "b" }; break; }
    }
    $("tg-prendi").setPointerCapture(evento.pointerId);
    if (trascino) { ricorda(); scelto = trascino.i; return; }
    trascino = { cerca: true };
    ferma();
    video.currentTime = Math.max(0, Math.min(durata(), s));
    disegnaSopra();
});
$("tg-prendi").addEventListener("pointermove", (evento) => {
    if (!mappa) return;
    const riquadro = $("tg-prendi").getBoundingClientRect();
    const s = daX(evento.clientX - riquadro.left);
    const soglia = (VICINO_PX / riquadro.width) * vista.larga;
    const vicino = pezzi.some((p) => Math.abs(p.a - s) < soglia || Math.abs(p.b - s) < soglia);
    $("tg-prendi").style.cursor = (trascino && !trascino.cerca) || vicino ? "ew-resize" : "text";
    if (!trascino) return;
    if (trascino.cerca) {
        cercaA = s;
        if (!cercaPresto) cercaPresto = requestAnimationFrame(cercaOra);
        return;
    }
    const p = pezzi[trascino.i];
    if (trascino.lato === "a") {
        const nuovo = chiaveSotto(Math.max(0, s));
        if (nuovo < p.b - SCARTO) p.a = nuovo;
    } else {
        const nuovo = chiaveSopra(Math.min(durata(), s));
        if (nuovo > p.a + SCARTO) p.b = nuovo;
    }
    disegnaSopra();
});
let cercaA = 0;
let cercaPresto = 0;
function cercaOra() {
    cercaPresto = 0;
    if (!mappa) return;
    video.currentTime = Math.max(0, Math.min(durata(), cercaA));
    disegnaSopra();
}
function lascia() {
    if (cercaPresto) { cancelAnimationFrame(cercaPresto); cercaOra(); }
    if (!trascino) return;
    const eraUnBordo = !trascino.cerca;
    trascino = null;
    if (eraUnBordo) { ordina(); tutto(); }
}
$("tg-prendi").addEventListener("pointerup", lascia);
$("tg-prendi").addEventListener("pointercancel", lascia);
$("tg-piste").addEventListener("wheel", (evento) => {
    if (!mappa) return;
    evento.preventDefault();
    const riquadro = $("tg-prendi").getBoundingClientRect();
    if (evento.shiftKey || Math.abs(evento.deltaX) > Math.abs(evento.deltaY)) {
        const spinta = ((evento.deltaX || evento.deltaY) / riquadro.width) * vista.larga;
        vista.da = Math.max(0, Math.min(durata() - vista.larga, vista.da + spinta));
        disegnaLineaPresto();
        return;
    }
    zoomA(vista.larga * (evento.deltaY > 0 ? 1.25 : 0.8), Math.max(0, Math.min(riquadro.width, evento.clientX - riquadro.left)), disegnaLineaPresto);
}, { passive: false });
$("tg-zoom").addEventListener("input", (evento) => {
    if (!mappa) return;
    const minimo = Math.min(durata(), ZOOM_MINIMO);
    const larga = durata() / Math.pow(durata() / minimo, Number(evento.target.value) / 100);
    const perno = Math.max(0, Math.min(1, (adesso() - vista.da) / vista.larga)) * larghezza();
    zoomA(larga, perno);
});
function suPanoramica(evento) {
    if (!mappa) return;
    const riquadro = $("tg-panoramica").getBoundingClientRect();
    const s = Math.max(0, Math.min(durata(), ((evento.clientX - riquadro.left) / riquadro.width) * durata()));
    vista.da = Math.max(0, Math.min(durata() - vista.larga, s - vista.larga / 2));
    ferma();
    video.currentTime = s;
    disegnaLinea();
}
$("tg-panoramica").addEventListener("pointerdown", (evento) => {
    $("tg-panoramica").setPointerCapture(evento.pointerId);
    suPanoramica(evento);
    const muovi = (altro) => suPanoramica(altro);
    const fine = () => {
        $("tg-panoramica").removeEventListener("pointermove", muovi);
        $("tg-panoramica").removeEventListener("pointerup", fine);
    };
    $("tg-panoramica").addEventListener("pointermove", muovi);
    $("tg-panoramica").addEventListener("pointerup", fine);
});
window.addEventListener("resize", () => { if (mappa) disegnaLinea(); });
function buttaLeScelte() {
    if (!copre?.acceso()) return null;
    return fetch(`/api/ritocco-video/${fileId}/chiudi`, {
        method: "POST", keepalive: true, headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ butta: true }),
    }).catch(() => {});
}
window.addEventListener("pagehide", buttaLeScelte);
window.addEventListener("pageshow", (evento) => { if (evento.persisted && copre?.acceso()) window.location.reload(); });

requestAnimationFrame((ora) => { ultimoPasso = ora; passo(ora); });
prepara();
