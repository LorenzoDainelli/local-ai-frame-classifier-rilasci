import { chiedi, leggiDatiIncorporati, movimentoAcceso, qualcosaSopraLaPagina, quandoSiFerma,
         siStaScrivendo,
         scattiAParole } from "./comune.js";
import { e as tastoDi, usaZona } from "./tasti.js";
import { postoDellaGriglia, rimettiLaGriglia } from "./torna.js";

usaZona("galleria");

const QUANTE_IN_ONDA = 24;

const SPAZIO = 12;
const ULTIMA_RIGA_MASSIMA = 2.4;

const SPUNTA_SCELTA = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">'
    + '<path d="M6 12.5l4 4 8-9" pathLength="1"/></svg>';

const MINIMA = 90;
const MASSIMA = 320;
const PASSO = 10;

const ATTESA_DEL_FILMATO = 250;
const DOPO_LO_SCORRIMENTO = 200;

function chiaveDellaMemoria(schermata) {
    return `officina.griglia.${schermata}`;
}

function altezzaRicordata(schermata) {
    if (!schermata) return null;
    try {
        const scritto = window.localStorage.getItem(chiaveDellaMemoria(schermata));
        const numero = Number(scritto);
        return Number.isFinite(numero) && numero >= MINIMA && numero <= MASSIMA
            ? numero : null;
    } catch (errore) {

        return null;
    }
}

function ricorda(schermata, altezza) {
    if (!schermata) return;
    try {
        window.localStorage.setItem(chiaveDellaMemoria(schermata), String(altezza));
    } catch (errore) {  }
}

export function limita(altezza) {
    return Math.max(MINIMA, Math.min(MASSIMA, Math.round(altezza)));
}

function spegni(filmato) {
    filmato.removeAttribute("src");
    filmato.load();
    filmato.remove();
}

export class Griglia {
    constructor(elemento, opzioni = {}) {
        this.elemento = elemento;
        this.schermata = opzioni.schermata || "";
        this.altezzaRiga = altezzaRicordata(this.schermata)
            || opzioni.altezzaRiga || 150;
        this.mosaico = opzioni.mosaico !== false;
        this.indirizzo = opzioni.indirizzo || "/api/griglia";
        this.coda = opzioni.coda || "";
        this.scatti = [];
        this.selezione = new Set();
        this.caricate = new Set();
        this.ultimoIndice = null;
        this.finito = false;
        this.staCaricando = false;
        this.osservatore = this._creaOsservatore();
        this.alCambioSelezione = opzioni.alCambioSelezione || (() => {});
        this._passaggio = null;
        this._scorsoAlle = -Infinity;

        window.addEventListener("resize", quandoSiFerma(() => this.disegna()));
        this.elemento.addEventListener("scroll", () => {
            this._scorsoAlle = performance.now();
            this._fermaIlFilmato();
            this._forseAltraPagina();
        });
        this.elemento.addEventListener("mousedown", () => this._fermaIlFilmato());
        this.elemento.addEventListener("dragstart", () => this._fermaIlFilmato());
        window.addEventListener("pagehide", () => this._fermaIlFilmato());
        document.addEventListener("visibilitychange", () => {
            if (document.hidden) this._fermaIlFilmato();
        });
        document.addEventListener("keydown", (evento) => {

            if (qualcosaSopraLaPagina()) return;
            this._tasti(evento);
        });
    }

    cambiaAltezza(altezza) {
        const nuova = limita(altezza);
        if (nuova === this.altezzaRiga) return nuova;
        this.altezzaRiga = nuova;
        ricorda(this.schermata, nuova);
        const prima = this._posizioni();
        this.disegna();
        this._scivolano(prima);
        return nuova;
    }

    aggiungi(scatti) {
        const primaVolta = this.scatti.length === 0;
        const da = this.scatti.length;
        this.scatti.push(...scatti);
        if (scatti.length === 0) this.finito = true;
        if (scatti.length && !this._allunga(da)) this.disegna();
        if (primaVolta && this.scatti.length && window.movimenti) window.movimenti.grigliaArrivata(this.elemento);
    }

    _larghezza() {
        const stile = getComputedStyle(this.elemento);
        return this.elemento.clientWidth
            - parseFloat(stile.paddingLeft || 0)
            - parseFloat(stile.paddingRight || 0);
    }

    _allunga(da) {
        const fatto = this._disegnato;
        if (!fatto || da === 0 || fatto.mosaico !== this.mosaico
                || fatto.altezzaRiga !== this.altezzaRiga || !fatto.ultima?.isConnected) return false;
        const larghezza = this._larghezza();
        if (larghezza !== fatto.larghezza) return false;
        if (!this.mosaico) {
            for (let indice = da; indice < this.scatti.length; indice += 1) {
                fatto.ultima.append(this._scheda(this.scatti[indice], indice));
            }
        } else {
            if (fatto.ultima.contains(this._passaggio?.zona)) this._fermaIlFilmato();
            fatto.ultima.remove();
            this._mettiInRighe(fatto.inizioUltima, larghezza);
        }
        return true;
    }

    _mettiInRighe(da, larghezza) {
        let riga = [];
        let sommaProporzioni = 0;
        let inizio = da;
        let ultima = null;
        const metti = (elemento) => {
            this.elemento.append(elemento);
            ultima = elemento;
        };
        for (let indice = da; indice < this.scatti.length; indice += 1) {
            const scatto = this.scatti[indice];
            riga.push({ scatto, indice });
            sommaProporzioni += scatto.proporzione;

            const larghezzaStimata = sommaProporzioni * this.altezzaRiga
                                     + (riga.length - 1) * SPAZIO;
            if (larghezzaStimata >= larghezza) {
                metti(this._riga(riga, sommaProporzioni, larghezza, false));
                riga = [];
                sommaProporzioni = 0;
                inizio = indice + 1;
            }
        }
        if (riga.length) {
            metti(this._riga(riga, sommaProporzioni, larghezza, true));
            this._disegnato = { larghezza, mosaico: true, altezzaRiga: this.altezzaRiga,
                                inizioUltima: inizio, ultima };
        } else {
            this._disegnato = null;
        }
    }

    disegna() {
        this._fermaIlFilmato();
        this._disegnato = null;
        const larghezza = this._larghezza();
        this.elemento.classList.toggle("senza-mosaico", !this.mosaico);
        this.elemento.replaceChildren();

        if (this.scatti.length === 0) {
            const vuoto = document.createElement("div");
            vuoto.className = "griglia-vuota";
            const passa = document.createElement("span");
            passa.className = "fotina-passa";
            passa.setAttribute("aria-hidden", "true");
            const scritta = document.createElement("span");
            scritta.textContent = "Nessuno scatto con questi filtri.";
            vuoto.append(passa, scritta);
            this.elemento.append(vuoto);
            return;
        }

        if (!this.mosaico) {
            const riga = document.createElement("div");
            riga.className = "riga-griglia";
            this.scatti.forEach((scatto, indice) => riga.append(this._scheda(scatto, indice)));
            this.elemento.append(riga);
            this._disegnato = { larghezza, mosaico: false, altezzaRiga: this.altezzaRiga,
                                inizioUltima: 0, ultima: riga };
            return;
        }

        this._mettiInRighe(0, larghezza);
    }

    _posizioni() {
        const fuori = new Map();
        if (!window.movimenti?.acceso()) return fuori;
        const cornice = this.elemento.getBoundingClientRect();
        this.elemento.querySelectorAll(".scheda").forEach((scheda) => {
            const r = scheda.getBoundingClientRect();
            if (r.bottom < cornice.top - 200 || r.top > cornice.bottom + 200) return;
            fuori.set(scheda.dataset.id, r);
        });
        return fuori;
    }

    _scivolano(prima) {
        if (!prima.size) return;
        const cornice = this.elemento.getBoundingClientRect();
        this.elemento.querySelectorAll(".scheda").forEach((scheda, n) => {
            const era = prima.get(scheda.dataset.id);
            const r = scheda.getBoundingClientRect();
            if (!era || r.bottom < cornice.top || r.top > cornice.bottom) return;
            scheda.classList.remove("in-onda");
            scheda.style.transformOrigin = "0 0";
            window.movimenti.anima(scheda, [
                { transform: `translate(${era.left - r.left}px,${era.top - r.top}px) scale(${era.width / r.width},${era.height / r.height})` },
                { transform: "none" }], { e: "viva", r: Math.min(n, 40) * 4 });
        });
    }

    _riga(voci, sommaProporzioni, larghezza, ultima) {
        const spazioTotale = (voci.length - 1) * SPAZIO;
        let altezza = (larghezza - spazioTotale) / sommaProporzioni;
        if (ultima) {

            altezza = Math.min(altezza, this.altezzaRiga * ULTIMA_RIGA_MASSIMA);
        }
        const elemento = document.createElement("div");
        elemento.className = "riga-griglia";
        elemento.style.height = `${Math.round(altezza)}px`;
        voci.forEach(({ scatto, indice }) => {
            const scheda = this._scheda(scatto, indice);
            scheda.style.width = `${Math.round(altezza * scatto.proporzione)}px`;
            elemento.append(scheda);
        });
        return elemento;
    }

    _scheda(scatto, indice) {
        const scheda = document.createElement("article");
        scheda.className = "scheda";
        scheda.dataset.id = scatto.id;
        scheda.dataset.indice = indice;
        if (this.selezione.has(scatto.id)) scheda.classList.add("scelta-attiva");
        if (indice < QUANTE_IN_ONDA) {
            scheda.classList.add("in-onda");
            scheda.style.setProperty("--onda", indice);
        }

        const zona = document.createElement("div");
        zona.className = "immagine";

        const figura = document.createElement("img");
        figura.className = "in-arrivo";
        figura.alt = "";
        figura.loading = "lazy";
        figura.decoding = "async";
        figura.dataset.sorgente = scatto.file_id ? `/miniatura/${scatto.file_id}` : "";
        if (!scatto.file_id) zona.classList.add("senza-anteprima");
        if (scatto.colore) zona.style.setProperty("--colore-medio", scatto.colore);

        const apri = document.createElement("a");
        apri.className = "apri";
        apri.href = `/scatto/${scatto.id}${this.coda}`;
        apri.setAttribute("aria-label", this._comeSiChiama(scatto));
        apri.append(figura);
        zona.append(apri);

        if (scatto.genere !== "foto") {
            const segno = document.createElement("span");
            segno.className = "segno";
            segno.textContent = scatto.genere === "live" ? "◎ LIVE" : (scatto.durata || "video");
            zona.append(segno);
        }

        if (scatto.genere === "live") {
            zona.addEventListener("mouseenter", () => {
                if (zona.querySelector("video.live-al-passaggio")) return;
                const filmato = document.createElement("video");
                filmato.className = "live-al-passaggio";
                filmato.muted = filmato.loop = filmato.playsInline = true;
                filmato.addEventListener("loadeddata", () => {
                    filmato.classList.add("pronta");
                    filmato.play().catch(() => {});
                }, { once: true });
                filmato.addEventListener("error", () => filmato.remove(), { once: true });
                filmato.src = `/live/${scatto.id}?sfiora=1`;
                apri.append(filmato);
            });
            zona.addEventListener("mouseleave", () => {
                const filmato = zona.querySelector("video.live-al-passaggio");
                if (filmato) spegni(filmato);
            });
        }

        if (scatto.genere === "video" && scatto.file_id) this._videoAlPassaggio(zona, apri, scatto);

        if (scatto.doppia) {
            const bollo = document.createElement("button");
            bollo.className = "bollo";
            bollo.type = "button";
            bollo.textContent = "doppia";
            bollo.title = "Sembra la stessa fotografia di un'altra: guardale";
            bollo.addEventListener("click", (evento) => {
                evento.stopPropagation();
                window.location.href =
                    `/doppioni?gruppo=${encodeURIComponent(scatto.doppia)}`;
            });
            zona.append(bollo);
        }

        const scelta = document.createElement("button");
        scelta.className = "scelta";
        scelta.type = "button";
        scelta.setAttribute("aria-label", "seleziona");
        scelta.innerHTML = SPUNTA_SCELTA;
        scelta.addEventListener("click", (evento) => {
            evento.stopPropagation();
            this._scegli(indice, { aggiungi: true });
        });
        zona.append(scelta);
        scheda.append(zona);

        scheda.addEventListener("contextmenu", (evento) => {
            if (!scatto.file_id) return;
            evento.preventDefault();
            this._anteprima(indice);
        });

        scheda.addEventListener("click", (evento) => {
            if (evento.shiftKey || evento.ctrlKey || evento.metaKey) {
                evento.preventDefault();
                this._scegli(indice, {
                    intervallo: evento.shiftKey,
                    aggiungi: evento.ctrlKey || evento.metaKey,
                });
            } else if (!evento.target.closest("a.apri")) {

                window.location.href = `/scatto/${scatto.id}${this.coda}`;
            }
        });

        if (figura.dataset.sorgente && this.caricate.has(figura.dataset.sorgente)) {
            figura.src = figura.dataset.sorgente;
            figura.className = "arrivata";
            scheda.classList.remove("in-onda");
        } else {
            this.osservatore.observe(figura);
        }
        return scheda;
    }

    _videoAlPassaggio(zona, apri, scatto) {
        const sopra = (evento) => this._aspettaIlFilmato(evento, zona, apri, scatto);
        zona.addEventListener("mouseenter", sopra);
        zona.addEventListener("mousemove", sopra);
        zona.addEventListener("mouseleave", () => {
            if (this._passaggio?.zona === zona) this._fermaIlFilmato();
        });
    }

    _puoPartireUnFilmato(evento) {
        return !this.selezione.size
            && !(evento && (evento.buttons || evento.shiftKey || evento.ctrlKey || evento.metaKey))
            && performance.now() - this._scorsoAlle > DOPO_LO_SCORRIMENTO
            && !qualcosaSopraLaPagina() && !document.querySelector(".anteprima")
            && movimentoAcceso();
    }

    _aspettaIlFilmato(evento, zona, apri, scatto) {
        if (this._passaggio?.zona === zona || !this._puoPartireUnFilmato(evento)) return;
        this._fermaIlFilmato();
        const passaggio = { zona, filmato: null };
        passaggio.attesa = setTimeout(() => {
            if (!zona.matches(":hover") || !this._puoPartireUnFilmato()) {
                this._passaggio = null;
                return;
            }
            const filmato = document.createElement("video");
            filmato.className = "video-al-passaggio";
            filmato.muted = filmato.loop = filmato.playsInline = true;
            filmato.preload = "metadata";
            filmato.addEventListener("loadedmetadata", () => {
                if (!filmato.videoWidth) { spegni(filmato); return; }
                filmato.play().catch(() => {});
            }, { once: true });
            filmato.addEventListener("loadeddata", () => filmato.classList.add("pronta"), { once: true });
            filmato.addEventListener("error", () => spegni(filmato), { once: true });
            filmato.src = `/originale/${scatto.file_id}?sfiora=1`;
            apri.append(filmato);
            passaggio.filmato = filmato;
        }, ATTESA_DEL_FILMATO);
        this._passaggio = passaggio;
    }

    _fermaIlFilmato() {
        const passaggio = this._passaggio;
        if (!passaggio) return;
        this._passaggio = null;
        clearTimeout(passaggio.attesa);
        if (passaggio.filmato) spegni(passaggio.filmato);
    }

    _comeSiChiama(scatto) {

        const genere = scatto.genere === "foto" ? "la fotografia" : "il video";
        const etichette = (scatto.etichette || [])
            .slice(0, 3).map((e) => e.nome).join(", ");
        return etichette
            ? `Apri ${genere}: ${etichette}`
            : `Apri ${genere} senza etichette`;
    }

    _creaOsservatore() {

        return new IntersectionObserver((voci, osservatore) => {
            voci.forEach((voce) => {
                if (!voce.isIntersecting) return;
                const figura = voce.target;
                osservatore.unobserve(figura);
                if (!figura.dataset.sorgente) return;
                figura.closest(".immagine")?.classList.add("colorata");
                figura.src = figura.dataset.sorgente;
                figura.addEventListener("load", () => {
                    this.caricate.add(figura.dataset.sorgente);
                    figura.classList.remove("in-arrivo");
                    figura.classList.add("arrivata");
                }, { once: true });
                figura.addEventListener("error", () => {
                    const zona = figura.closest(".immagine");
                    if (zona) zona.classList.add("senza-anteprima");
                }, { once: true });
            });
        }, { root: this.elemento, rootMargin: "600px" });
    }

    _scegli(indice, { intervallo = false, aggiungi = false } = {}) {
        const scatto = this.scatti[indice];
        if (!scatto) return;

        if (intervallo && this.ultimoIndice !== null) {

            const [da, a] = [this.ultimoIndice, indice].sort((x, y) => x - y);
            this.inOnda = new Map();
            for (let i = da; i <= a; i += 1) {
                const id = this.scatti[i].id;
                if (!this.selezione.has(id)) this.inOnda.set(id, Math.abs(i - this.ultimoIndice));
                this.selezione.add(id);
            }
        } else if (aggiungi) {
            if (this.selezione.has(scatto.id)) this.selezione.delete(scatto.id);
            else this.selezione.add(scatto.id);
            this.ultimoIndice = indice;
        } else {
            this.selezione = new Set([scatto.id]);
            this.ultimoIndice = indice;
        }
        this._aggiornaSegni();
    }

    selezionaTutti() {
        this.scatti.forEach((scatto) => this.selezione.add(scatto.id));
        this._aggiornaSegni();
    }

    deseleziona() {
        this.selezione.clear();
        this.ultimoIndice = null;
        this._aggiornaSegni();
    }

    _aggiornaSegni() {
        if (this.selezione.size) this._fermaIlFilmato();
        const onda = this.inOnda || new Map();
        this.inOnda = null;
        this.elemento.querySelectorAll(".scheda").forEach((scheda) => {
            const id = Number(scheda.dataset.id);
            const dentro = this.selezione.has(id);
            if (onda.has(id) && window.movimenti?.acceso()) {
                const ritardo = Math.min(onda.get(id), 30) * 55;
                scheda.style.setProperty("--ritardo", `${ritardo}ms`);
                setTimeout(() => scheda.style.removeProperty("--ritardo"), ritardo + 700);
                window.movimenti.anima(scheda, [{ transform: "scale(1)" }, { transform: "scale(.93)" }, { transform: "scale(1)" }],
                                       { d: 300, r: ritardo, f: "none" });
            }
            scheda.classList.toggle("scelta-attiva", dentro);
        });
        this.alCambioSelezione(this.selezione);
    }

    _tasti(evento) {
        if (siStaScrivendo(document.activeElement)) return;

        if (tastoDi(evento, "galleria.anteprima")) {
            evento.preventDefault();
            this._anteprima();
            return;
        }
        if (evento.key === "Escape") {
            if (document.querySelector(".anteprima")) this._chiudiAnteprima();
            else this.deseleziona();
            return;
        }
        if (tastoDi(evento, "galleria.tutti")) {
            evento.preventDefault();
            this.selezionaTutti();
            return;
        }

        if (["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp"].includes(evento.key)) {
            evento.preventDefault();
            const passo = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 5, ArrowUp: -5 }[evento.key];
            const partenza = this.ultimoIndice === null ? 0 : this.ultimoIndice + passo;
            const indice = Math.max(0, Math.min(this.scatti.length - 1, partenza));
            this._scegli(indice);
            this.elemento.querySelector(`.scheda[data-indice="${indice}"]`)
                ?.scrollIntoView({ block: "nearest" });
        }
    }

    _anteprima(indice = this.ultimoIndice ?? 0) {
        if (document.querySelector(".anteprima")) { this._chiudiAnteprima(); return; }
        const scatto = this.scatti[indice];
        if (!scatto || !scatto.file_id) return;
        this._fermaIlFilmato();
        const scheda = this.elemento.querySelector(`.scheda[data-indice="${indice}"]`);
        const zona = scheda?.querySelector(".immagine");
        const mini = zona?.querySelector("img");

        const strato = document.createElement("div");
        strato.className = "anteprima";
        strato.setAttribute("role", "dialog");
        strato.setAttribute("aria-modal", "true");
        strato.setAttribute("aria-label", "Foto ingrandita: tasto destro, clic o Esc per chiudere");
        const velo = document.createElement("div");
        velo.className = "anteprima-velo";
        const figura = document.createElement("img");
        figura.alt = "";
        figura.src = mini?.currentSrc || `/miniatura/${scatto.file_id}`;
        const sotto = document.createElement("div");
        sotto.className = "sotto";
        sotto.textContent = "tasto destro, clic o Esc per chiudere";
        strato.append(velo, figura, sotto);
        const chiudi = (evento) => { evento.preventDefault(); this._chiudiAnteprima(); };
        strato.addEventListener("click", chiudi);
        strato.addEventListener("contextmenu", chiudi);
        document.body.append(strato);

        const grande = new Image();
        grande.src = `/immagine/${scatto.file_id}?lato=1600`;
        grande.decode().then(() => { if (figura.isConnected) figura.src = grande.src; }).catch(() => {});

        const larga = mini?.naturalWidth || zona?.clientWidth || 0;
        const alta = mini?.naturalHeight || zona?.clientHeight || 0;
        if (larga && alta) {
            const bordo = parseFloat(getComputedStyle(strato).paddingLeft) || 32;
            const k = Math.min((window.innerWidth - 2 * bordo) / larga, (window.innerHeight - 2 * bordo) / alta);
            figura.style.width = `${Math.round(larga * k)}px`;
            figura.style.height = `${Math.round(alta * k)}px`;
        }
        this._aperta = { zona, figura, velo, strato };
        if (!zona || !window.movimenti?.acceso()) return;
        const da = zona.getBoundingClientRect(), a = figura.getBoundingClientRect();
        if (!a.width || !a.height) return;
        zona.style.visibility = "hidden";
        figura.animate([
            { transform: `translate(${da.left - a.left}px, ${da.top - a.top}px) scale(${da.width / a.width}, ${da.height / a.height})`, borderRadius: "8px" },
            { transform: "none", borderRadius: "6px" },
        ], { duration: 360, easing: "cubic-bezier(.2,.8,.2,1)" });
        velo.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 360, easing: "cubic-bezier(.2,.8,.2,1)" });
        sotto.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260, delay: 200, fill: "backwards" });
    }

    _chiudiAnteprima() {
        const aperta = this._aperta;
        this._aperta = null;
        const strato = aperta?.strato || document.querySelector(".anteprima");
        if (!strato) return;
        const via = () => { strato.remove(); if (aperta?.zona) aperta.zona.style.visibility = ""; };
        if (!aperta?.zona?.isConnected || !window.movimenti?.acceso()) { via(); return; }
        const verso = aperta.zona.getBoundingClientRect(), ora = aperta.figura.getBoundingClientRect();
        const dentro = verso.bottom > 0 && verso.top < window.innerHeight && verso.width > 0;
        if (!dentro || !ora.width) { via(); return; }
        strato.style.pointerEvents = "none";
        aperta.figura.animate([
            { transform: "none" },
            { transform: `translate(${verso.left - ora.left}px, ${verso.top - ora.top}px) scale(${verso.width / ora.width}, ${verso.height / ora.height})`, borderRadius: "8px" },
        ], { duration: 260, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" }).finished.then(via, via);
        aperta.velo.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 260, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" });
        strato.querySelector(".sotto")?.remove();
    }

    async _forseAltraPagina() {
        if (this.finito || this.staCaricando) return;
        const mancano = this.elemento.scrollHeight - this.elemento.scrollTop
                        - this.elemento.clientHeight;
        if (mancano > 1200) return;
        await this.altraPagina();
    }

    async altraPagina() {
        if (this.finito || this.staCaricando) return;
        this.staCaricando = true;
        try {
            const parametri = new URLSearchParams(window.location.search);
            parametri.set("da", String(this.scatti.length));
            const dati = await chiedi(`${this.indirizzo}?${parametri.toString()}`);
            this.aggiungi(dati.scatti || []);
        } finally {
            this.staCaricando = false;
        }
    }
}

export function contoSelezione(selezione) {
    return scattiAParole(selezione.size);
}

export function avvia(opzioni) {
    const elemento = document.querySelector(".griglia");
    if (!elemento) return null;
    const dati = leggiDatiIncorporati("dati-griglia") || { scatti: [] };
    const griglia = new Griglia(elemento, { ...opzioni, ...(dati.opzioni || {}) });
    griglia.aggiungi(dati.scatti);
    collegaIlCursore(griglia);
    riportaDovEri(griglia);
    return griglia;
}

async function riportaDovEri(griglia) {
    const posto = postoDellaGriglia(griglia);
    if (!posto) return;
    while (!griglia.finito && griglia.scatti.length < posto.quante) {
        if (griglia.staCaricando) { await new Promise((fatto) => setTimeout(fatto, 60)); continue; }
        const prima = griglia.scatti.length;
        await griglia.altraPagina();
        if (griglia.scatti.length === prima) break;
    }
    requestAnimationFrame(() => rimettiLaGriglia(griglia, posto));
}

function collegaIlCursore(griglia) {
    const cursore = document.getElementById("misura-griglia");
    if (cursore) {
        cursore.min = MINIMA;
        cursore.max = MASSIMA;
        cursore.step = PASSO;
        cursore.value = griglia.altezzaRiga;
        cursore.addEventListener("input", () => {
            griglia.cambiaAltezza(Number(cursore.value));
        });
    }

    griglia.elemento.addEventListener("wheel", (evento) => {
        if (!evento.ctrlKey) return;

        evento.preventDefault();
        const fatta = griglia.cambiaAltezza(
            griglia.altezzaRiga + (evento.deltaY < 0 ? PASSO : -PASSO));
        if (cursore) cursore.value = fatta;
    }, { passive: false });
}
