import { chiediSeSi } from "/statici/js/finestrina.js";

const DAL_FISSO = new Set(["stato_del_programma", "come_vanno_i_motori", "prepara_i_motori",
    "salva_la_chiave", "togli_la_chiave", "aggiornamento", "aggiorna_adesso",
    "rifiuta_aggiornamento", "apri_l_archivio_sicuro", "cerca_aggiornamenti"]);
const locale = () => window.pywebview && window.pywebview.api;
let fisso = null;

const PAZIENZA = 8000;

function entro(promessa, millisecondi) {
    let timer;
    const scade = new Promise((_, no) => {
        timer = setTimeout(() => no(new Error("tempo scaduto")), millisecondi);
    });
    return Promise.race([promessa, scade]).finally(() => clearTimeout(timer));
}

async function chiediAlFisso(azione, argomenti, millisecondi = PAZIENZA) {
    const ferma = new AbortController();
    const timer = setTimeout(() => ferma.abort(), millisecondi);
    const risposta = await fetch(`/api/programma/${azione}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(argomenti), signal: ferma.signal,
    }).finally(() => clearTimeout(timer));
    if (!risposta.ok) throw new Error(String(risposta.status));
    return risposta.json();
}

const api = () => fisso || locale();

export const nelProgramma = () => Boolean(api());

export async function apriLArchivioSicuro(password) {
    try {
        return await api().apri_l_archivio_sicuro(password);
    } catch (guasto) {
        return { errore: "Qualcosa è andato storto. Riprova." };
    }
}

async function guardaSeEIlFisso() {
    try {
        await chiediAlFisso("aggiornamento", [], 4000);
    } catch (errore) {
        return;
    }
    fisso = new Proxy({}, {
        get: (_, nome) => DAL_FISSO.has(nome)
            ? (...argomenti) => chiediAlFisso(nome, argomenti).catch(() => ({ errore: "Il fisso non risponde." }))
            : locale()[nome],
    });
}

const dentro = (chi) => document.querySelector(`[data-programma="${chi}"]`);
const tasto = (chi) => document.querySelector(`[data-programma-fai="${chi}"]`);

function gb(byte) {
    return `${(byte / 1073741824).toFixed(2).replace(".", ",")} GB`;
}

function scrivi(chi, testo) {
    const dove = dentro(chi);
    if (dove) dove.textContent = testo;
}

function nomeDellaVersione(versione) {
    const beta = /-beta\.?(\d+)$/.exec(versione || "");
    return beta ? `beta ${beta[1]}` : `versione ${versione}`;
}

let strisciaRimandata = null;

function aggiornamentoAParole(a) {
    if (a.canale === "sviluppo") {
        return "Questa copia gira dal codice: non si aggiorna da sola.";
    }
    if (a.fase === "scarico") {
        const quale = a.trovato ? `la ${nomeDellaVersione(a.trovato.versione)}` : "l'aggiornamento";
        return a.totale ? `Scarico ${quale}: ${gb(a.fatti)} di ${gb(a.totale)}.` : `Scarico ${quale}.`;
    }
    if (a.fase === "installo") return "Scaricato. Il programma si chiude e si aggiorna.";
    if (a.fase === "pronto_alla_prossima" && a.trovato) {
        return `È pronta la ${nomeDellaVersione(a.trovato.versione)}: riavvia ora, oppure si installa da sola quando chiudi.`;
    }
    if (a.fase === "guasto") return a.guasto;
    if (a.trovato) return `È pronta la versione ${a.trovato.versione}.`;
    if (a.in_sospeso) return `In sospeso: la versione ${a.in_sospeso.versione}, che avevi rifiutato.`;
    if (a.canale === "beta") return "Durante la prova si aggiorna da solo.";
    return "Nessun aggiornamento.";
}

function esitoAParole(a) {
    const quando = a.cercato_alle ? `Cercato alle ${a.cercato_alle}` : "Cercato adesso";
    if (a.esito === "irraggiungibile") {
        return `${quando}: GitHub non risponde a questo computer. Riprovo da solo fra 5 minuti.`;
    }
    if (a.esito === "non_firmato") {
        return `${quando}: c'è una versione nuova, ma non riesco a leggerne la firma, quindi non la installo. Riprovo fra 5 minuti.`;
    }
    if (a.esito === "rotto") {
        return `${quando}: il controllo si è rotto. Riprovo fra 5 minuti.`;
    }
    return `${quando}: nessun aggiornamento.`;
}

function motoriAParole(m) {
    if (m.lavora) return "Li sto preparando.";
    if (m.mancano.length && m.riavvio) {
        return "C'è una versione nuova dei motori: si prepara la prossima volta che apri il programma.";
    }
    if (m.mancano.length && m.vecchio) {
        return `Il motore dell'intelligenza che hai è troppo vecchio per aprire i modelli in sicurezza: va scaricato quello nuovo, ${m.quanto}.`;
    }
    if (m.mancano.length) {
        return `Non ci sono ancora: senza, il programma lavora senza i modelli grandi. Da scaricare: ${m.quanto}.`;
    }
    const dove = m.variante === "cpu" ? "sul processore" : `sulla scheda video${m.scheda ? ` (${m.scheda})` : ""}`;
    return `Pronti: i modelli girano ${dove}.`;
}

function chiaveAParole(s) {
    if (s.chiave_dall_ambiente) return "C'è, e arriva dalla variabile HF_TOKEN di questo computer.";
    if (s.chiave) return "C'è, custodita nel Gestore credenziali di Windows.";
    return "Non c'è. Serve solo per scaricare DINOv3.";
}

function nonRisponde(si) {
    const avviso = dentro("non-risponde");
    if (avviso) avviso.hidden = !si;
    const riprova = tasto("riprova");
    if (riprova) riprova.hidden = !si;
    if (!si) return;
    ["aggiornamento", "motori", "chiave"].forEach((chi) => scrivi(chi, "Non lo so ancora."));
}

async function riempi() {
    let stato = null;
    try {
        stato = await entro(Promise.resolve().then(() => api().stato_del_programma()), PAZIENZA);
    } catch (guasto) {
        stato = null;
    }
    if (!stato || stato.errore) {
        nonRisponde(true);
        return null;
    }
    nonRisponde(false);
    scrivi("versione", `${stato.versione} · ${stato.canale}`);
    scrivi("aggiornamento", aggiornamentoAParole(stato.aggiornamento));
    const a = stato.aggiornamento;
    tasto("aggiorna").hidden = !(a.trovato || a.in_sospeso)
        || (a.canale === "beta" && a.fase !== "pronto_alla_prossima")
        || ["scarico", "installo"].includes(a.fase);
    scrivi("motori", motoriAParole(stato.motori));
    tasto("motori").hidden = !stato.motori.mancano.length || stato.motori.lavora || stato.motori.riavvio;
    scrivi("chiave", chiaveAParole(stato));
    tasto("togli-chiave").hidden = !stato.chiave || stato.chiave_dall_ambiente;
    dentro("campo-chiave").hidden = stato.chiave;
    return stato;
}

function seguiIMotori() {
    const barra = dentro("barra-motori");
    const giro = setInterval(async () => {
        if (document.hidden) return;
        const m = await api().come_vanno_i_motori();
        barra.hidden = !m.totale;
        barra.querySelector(".fatto").style.width = `${m.percento || 0}%`;
        if (m.fase === "guasto") {
            scrivi("motori", m.guasto);
        } else if (m.totale) {
            scrivi("motori", `${m.detto || "Scarico."} ${gb(m.fatti)} di ${gb(m.totale)}.`);
        } else if (m.detto) {
            scrivi("motori", m.detto);
        }
        if (["finito", "guasto", "fermo"].includes(m.fase)) {
            clearInterval(giro);
            barra.hidden = true;
            if (m.fase !== "guasto") riempi();
        }
    }, 1000);
}

function seguiLAggiornamento() {
    const giro = setInterval(async () => {
        if (document.hidden) return;
        const a = await api().aggiornamento();
        mostraLaStriscia(a);
        if (dentro("aggiornamento")) scrivi("aggiornamento", aggiornamentoAParole(a));
        if (a.fase !== "scarico") clearInterval(giro);
    }, 1000);
}

function mostraLaStriscia(a) {
    const striscia = document.getElementById("striscia-aggiornamento");
    if (!striscia || !a) return;
    const finale = a.canale === "finale" && a.trovato
        && ["da_chiedere", "scarico", "installo", "guasto"].includes(a.fase);
    const beta = a.canale === "beta" && a.trovato && ["pronto_alla_prossima", "installo"].includes(a.fase)
        && strisciaRimandata !== a.trovato.versione;
    const daMostrare = finale || beta;
    const eraNascosta = striscia.hidden;
    striscia.hidden = !daMostrare;
    if (!daMostrare) return;
    if (eraNascosta) window.movimenti?.strisciaScende?.(striscia);
    striscia.dataset.canale = a.canale;
    striscia.dataset.versione = a.trovato.versione;
    striscia.querySelector('[data-aggiornamento="testo"]').textContent = aggiornamentoAParole(a);
    striscia.querySelector('[data-aggiornamento="aggiorna"]').textContent = beta ? "Riavvia ora" : "Aggiorna";
    striscia.querySelector('[data-aggiornamento="rifiuta"]').textContent = beta ? "Dopo" : "Rifiuta";
    const lavora = ["scarico", "installo"].includes(a.fase);
    striscia.querySelectorAll("button").forEach((b) => { b.hidden = lavora; });
}

async function cercaAdesso() {
    const rotella = tasto("cerca");
    rotella.disabled = true;
    rotella.classList.add("gira");
    scrivi("aggiornamento", "Cerco adesso…");
    try {
        let a = await api().cerca_aggiornamenti();
        if (a && a.errore) { scrivi("aggiornamento", a.errore); return; }
        const fine = Date.now() + 120000;
        while (a && a.cerco && Date.now() < fine) {
            await new Promise((pronto) => setTimeout(pronto, 1000));
            a = await api().aggiornamento();
            if (a && a.fase === "scarico") scrivi("aggiornamento", aggiornamentoAParole(a));
        }
        await riempi();
        mostraLaStriscia(a);
        if (a && a.cerco) {
            scrivi("aggiornamento", "Sto ancora cercando: la risposta arriva qui appena c'è.");
        } else if (a && !a.trovato && !a.in_sospeso && a.fase !== "guasto") {
            scrivi("aggiornamento", esitoAParole(a));
        }
    } catch (guasto) {
        scrivi("aggiornamento", "Il programma non risponde adesso: riprova tra poco.");
    } finally {
        rotella.disabled = false;
        rotella.classList.remove("gira");
    }
}

async function aggiorna() {
    const a = await api().aggiorna_adesso();
    if (a && a.errore) {
        scrivi("aggiornamento", a.errore);
        return;
    }
    seguiLAggiornamento();
}

function mostraLErrore(modulo, testo) {
    let avviso = modulo.querySelector("[data-errore-del-ponte]");
    if (!avviso) {
        avviso = document.createElement("div");
        avviso.className = "avviso forte";
        avviso.setAttribute("data-errore-del-ponte", "");
        avviso.setAttribute("role", "alert");
        modulo.prepend(avviso);
    }
    avviso.textContent = testo;
}

function quantoManca(secondi) {
    if (secondi === null || secondi === undefined) return "";
    const minuti = Math.max(1, Math.round(secondi / 60));
    if (minuti < 60) return ` · circa ${minuti} min`;
    return ` · circa ${Math.floor(minuti / 60)} h ${minuti % 60} min`;
}

function seguiLaPassword(modulo) {
    const riquadro = modulo.querySelector("[data-password-avanza]");
    if (!riquadro) return () => { };
    const cosa = riquadro.querySelector("[data-password-cosa]");
    const numeri = riquadro.querySelector("[data-password-numeri]");
    const barra = riquadro.querySelector(".fatto");
    riquadro.addEventListener("cancel", (evento) => evento.preventDefault());
    let giro = null;
    let basta = false;
    const fermo = (evento) => { evento.preventDefault(); evento.stopImmediatePropagation(); };
    const daFermare = ["keydown", "keyup", "mousedown", "mouseup", "auxclick"];
    const guarda = async () => {
        try {
            const come = await api().come_va_la_password();
            if (basta) return;
            if (come && come.in_corso) {
                if (!riquadro.open) {
                    riquadro.showModal();
                    daFermare.forEach((quale) => window.addEventListener(quale, fermo, true));
                }
                cosa.textContent = come.cosa;
                const percento = come.percento === null ? 0 : come.percento;
                barra.style.width = `${percento}%`;
                numeri.textContent = `${percento}%${quantoManca(come.mancano)}`;
            }
        } catch (guasto) { }
        if (!basta) giro = setTimeout(guarda, 700);
    };
    guarda();
    return () => {
        basta = true;
        clearTimeout(giro);
        daFermare.forEach((quale) => window.removeEventListener(quale, fermo, true));
        if (riquadro.open) riquadro.close();
    };
}

function passwordDalPonte() {
    const forziere = document.getElementById("modulo-forziere");
    if (forziere) {
        forziere.addEventListener("submit", async (evento) => {
            evento.preventDefault();
            const dati = new FormData(forziere);
            const campi = forziere.querySelectorAll('input[type="password"]');
            const tasto = forziere.querySelector('button[type="submit"]');
            tasto.disabled = true;
            forziere.querySelector("[data-errore-del-ponte]")?.remove();
            const smetti = seguiLaPassword(forziere);
            let esito;
            try {
                esito = await api().accendi_il_forziere(
                    String(dati.get("password") || ""), String(dati.get("ancora") || ""),
                    dati.get("su_carta") === "1", String(dati.get("dove_torno") || ""));
            } finally {
                smetti();
                tasto.disabled = false;
            }
            campi.forEach((campo) => { campo.value = ""; });
            if (esito && esito.errore) { mostraLErrore(forziere, esito.errore); return; }
            if (window.movimenti?.forziereAcceso) await window.movimenti.forziereAcceso();
            window.location.href = (esito && esito.vai) || "/";
        });
    }
    const sicuro = document.getElementById("modulo-archivio-sicuro");
    if (sicuro) {
        sicuro.addEventListener("submit", async (evento) => {
            evento.preventDefault();
            const campo = sicuro.querySelector('input[type="password"]');
            const tasto = sicuro.querySelector('button[type="submit"]');
            const valore = campo.value;
            campo.value = "";
            tasto.disabled = true;
            const esito = await api().apri_l_archivio_sicuro(valore);
            tasto.disabled = false;
            if (esito && esito.errore) {
                mostraLErrore(sicuro, esito.errore);
                campo.focus();
                return;
            }
            window.location.reload();
        });
    }
    const spegni = document.getElementById("modulo-spegni-forziere");
    if (spegni) {
        spegni.addEventListener("submit", async (evento) => {
            evento.preventDefault();
            const campo = spegni.querySelector('input[type="password"]');
            const spengo = await chiediSeSi({
                titolo: "Spengo il forziere?",
                sotto: "L'archivio torna una cartella senza password: chi usa il computer può aprire le foto.",
                tasto: "Tieni premuto per spegnere", annulla: "Lascia acceso", pericolo: true,
            });
            const valore = campo.value;
            campo.value = "";
            if (!spengo) return;
            const esito = await api().spegni_il_forziere(valore);
            if (esito && esito.errore) { mostraLErrore(spegni, esito.errore); return; }
            window.location.href = (esito && esito.vai) || "/impostazioni#c6";
        });
    }
    const conWindows = document.querySelector("[data-rientra-windows]");
    if (conWindows) {
        const prova = async () => {
            if (!api() || !api().rientra_con_windows) return;
            conWindows.disabled = true;
            const esito = await api().rientra_con_windows();
            conWindows.disabled = false;
            if (esito && esito.errore) {
                let avviso = document.querySelector(".avviso-blocco");
                if (!avviso) {
                    avviso = document.createElement("p");
                    avviso.className = "avviso-blocco";
                    avviso.setAttribute("role", "alert");
                    conWindows.parentElement.append(avviso);
                }
                avviso.textContent = esito.errore;
                return;
            }
            if (window.movimenti) await window.movimenti.apriArchivio();
            window.location.href = (esito && esito.vai) || "/";
        };
        conWindows.addEventListener("click", prova);
    }
    const blocco = document.querySelector("form.modulo-blocco");
    if (blocco) {
        blocco.addEventListener("submit", async (evento) => {
            evento.preventDefault();
            const campo = blocco.querySelector('input[type="password"]');
            const valore = campo.value;
            campo.value = "";
            const esito = await api().rientra(valore);
            if (esito && esito.errore) {
                if (window.movimenti) {
                    window.movimenti.passwordSbagliata(campo);
                    let avviso = document.querySelector(".avviso-blocco");
                    if (!avviso) {
                        avviso = document.createElement("p");
                        avviso.className = "avviso-blocco";
                        avviso.setAttribute("role", "alert");
                        blocco.after(avviso);
                    }
                    avviso.textContent = "Non è quella. Riprova.";
                    campo.focus();
                    return;
                }
                window.location.href = "/blocco?sbagliata=1";
                return;
            }
            if (window.movimenti) await window.movimenti.apriArchivio();
            window.location.href = (esito && esito.vai) || "/";
        });
    }
}

const PAROLE_DELLA_FORZA = ["troppo corta", "debole", "così così", "discreta", "buona",
                            "molto buona", "forte", "fortissima"];

export function forzaDellaPassword(password) {
    if (!password) return 0;
    let punti = Math.min(password.length, 24) / 3;
    const tipi = [/[a-zà-ù]/, /[A-ZÀ-Ù]/, /\d/, /[^A-Za-z0-9à-ùÀ-Ù]/].filter((tipo) => tipo.test(password)).length;
    punti += (tipi - 1) * 0.75;
    if (/(.)\1\1/.test(password)) punti -= 1;
    if (/^(password|12345678|qwerty|abcdefgh)/i.test(password)) punti = 1;
    if (password.length < 12) punti = Math.min(punti, 1);
    return Math.max(1, Math.min(8, Math.round(punti)));
}

function misuraLaForza() {
    const campo = document.querySelector("[data-misura-forza]");
    const zona = document.querySelector("[data-forza]");
    if (!campo || !zona) return;
    const riempie = zona.querySelector("[data-forza-riempie]");
    const parola = zona.querySelector("[data-forza-parola]");
    let prima = 0;
    campo.addEventListener("input", () => {
        const livello = forzaDellaPassword(campo.value);
        zona.hidden = livello === 0;
        if (livello === prima) return;
        const colore = `hsl(${Math.round(4 + (livello - 1) * 17)} 62% 48%)`;
        const dopo = { transform: `scaleX(${livello / 8})`, backgroundColor: colore };
        if (window.movimenti?.acceso()) {
            window.movimenti.anima(riempie, [{ transform: `scaleX(${prima / 8})`, backgroundColor: getComputedStyle(riempie).backgroundColor }, dopo],
                                   { e: "viva", f: "none" });
        }
        Object.assign(riempie.style, dopo);
        parola.textContent = livello ? PAROLE_DELLA_FORZA[livello - 1] : "";
        parola.style.color = colore;
        prima = livello;
    });
}

misuraLaForza();

function ricordaIlProgramma() {
    try { sessionStorage.setItem("officina.nel_programma", "1"); } catch (guasto) { return; }
}

function collega() {
    ricordaIlProgramma();
    document.querySelectorAll("[data-solo-nel-programma]").forEach((e) => { e.hidden = false; });
    window.dispatchEvent(new Event("programma-collegato"));
    passwordDalPonte();
    window.chiediDiChiudere = (testo) => {
        chiediSeSi({ titolo: "Chiudo il programma?", sotto: testo, tasto: "Chiudi", annulla: "Resta aperto" })
            .then((si) => { if (si) api().chiudi_comunque(); });
        return true;
    };

    const striscia = document.getElementById("striscia-aggiornamento");
    if (striscia) {
        striscia.querySelector('[data-aggiornamento="aggiorna"]').addEventListener("click", aggiorna);
        striscia.querySelector('[data-aggiornamento="rifiuta"]').addEventListener("click", async () => {
            if (striscia.dataset.canale === "beta") {
                strisciaRimandata = striscia.dataset.versione;
                striscia.hidden = true;
                return;
            }
            const a = await api().rifiuta_aggiornamento();
            mostraLaStriscia(a);
            if (dentro("aggiornamento")) riempi();
        });
        api().aggiornamento().then(mostraLaStriscia);
        setInterval(() => { api().aggiornamento().then(mostraLaStriscia).catch(() => {}); }, 30000);
    }

    if (!dentro("versione")) {
        if (dentro("campo-chiave")) collegaLaChiave();
        return;
    }
    const primaVolta = () => riempi().then((stato) => {
        if (stato && stato.motori.lavora) seguiIMotori();
    });
    primaVolta();
    tasto("riprova").addEventListener("click", () => {
        ["aggiornamento", "motori", "chiave"].forEach((chi) => scrivi(chi, "Chiedo al programma…"));
        nonRisponde(false);
        primaVolta();
    });
    tasto("aggiorna").addEventListener("click", aggiorna);
    tasto("cerca").addEventListener("click", cercaAdesso);
    tasto("motori").addEventListener("click", async () => {
        const m = await api().prepara_i_motori();
        if (m && m.errore) { scrivi("motori", m.errore); return; }
        tasto("motori").hidden = true;
        seguiIMotori();
    });
    tasto("salva-chiave").addEventListener("click", async () => {
        const campo = dentro("nuova-chiave");
        const valore = campo.value;
        campo.value = "";
        const esito = await api().salva_la_chiave(valore);
        if (esito && esito.errore) { scrivi("chiave", esito.errore); return; }
        riempi();
    });
    tasto("togli-chiave").addEventListener("click", async () => {
        await api().togli_la_chiave();
        riempi();
    });
}

async function soloLaChiave() {
    const stato = await api().stato_del_programma();
    if (!stato || stato.errore) return;
    scrivi("chiave", chiaveAParole(stato));
    tasto("togli-chiave").hidden = !stato.chiave || stato.chiave_dall_ambiente;
    dentro("campo-chiave").hidden = stato.chiave;
}

function collegaLaChiave() {
    soloLaChiave();
    tasto("salva-chiave").addEventListener("click", async () => {
        const campo = dentro("nuova-chiave");
        const valore = campo.value;
        campo.value = "";
        const esito = await api().salva_la_chiave(valore);
        if (esito && esito.errore) { scrivi("chiave", esito.errore); return; }
        soloLaChiave();
    });
    tasto("togli-chiave").addEventListener("click", async () => {
        await api().togli_la_chiave();
        soloLaChiave();
    });
}

async function parti() {
    await guardaSeEIlFisso();
    collega();
}

if (locale()) {
    parti();
} else {
    window.addEventListener("pywebviewready", parti, { once: true });
}
