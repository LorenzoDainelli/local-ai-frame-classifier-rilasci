const OGNI = 2000;
const inCorso = new Map();
const vegliati = new WeakSet();

function aMinuti(millisecondi) {
    const tutti = Math.round((millisecondi || 0) / 1000);
    return `${Math.floor(tutti / 60)}:${String(tutti % 60).padStart(2, "0")}`;
}

const aspetta = (ms) => new Promise((fatto) => setTimeout(fatto, ms));

async function json(indirizzo, opzioni) {
    const risposta = await fetch(indirizzo, opzioni);
    if (!risposta.ok) throw new Error("La copia del video non risponde: riprova fra poco.");
    return risposta.json();
}

async function preparaLaCopia(fileId, sotto, scrivi) {
    const parte = `/api/copia-video/${fileId}${sotto ? "?sotto=1" : ""}`;
    for (;;) {
        const chiesta = await json(parte, { method: "POST" });
        if (chiesta.guasto) throw new Error(chiesta.guasto);
        if (chiesta.partita) break;
        scrivi("Il video non si apre così com'è: aspetto che finisca un'altra copia, poi preparo la sua.");
        while ((await json("/api/copia-video")).sta_lavorando) await aspetta(OGNI);
    }
    for (;;) {
        const stato = await json("/api/copia-video");
        if (stato.guasto) throw new Error(stato.guasto);
        if (!stato.sta_lavorando) return;
        scrivi(stato.totale
            ? `Il video non si apre così com'è: preparo una copia che si vede, ${aMinuti(stato.fatti)} di ${aMinuti(stato.totale)}.`
            : "Il video non si apre così com'è: preparo una copia che si vede.");
        await aspetta(OGNI);
    }
}

function laCopia(fileId, sotto, scrivi) {
    const chiave = `${fileId}:${sotto ? 1 : 0}`;
    let lavoro = inCorso.get(chiave);
    if (!lavoro) {
        lavoro = preparaLaCopia(fileId, sotto, scrivi).finally(() => inCorso.delete(chiave));
        inCorso.set(chiave, lavoro);
    }
    return lavoro;
}

export function videoCheSiVede(video, quale, { sotto = false, alGuasto = null, poi = null } = {}) {
    if (vegliati.has(video)) return video;
    vegliati.add(video);
    const fileDi = typeof quale === "function" ? quale : () => quale;
    const provate = new Map();
    let riga = null;
    const scrivi = (testo) => {
        if (!video.isConnected) return;
        if (!riga || !riga.isConnected) {
            riga = document.createElement("p");
            riga.className = "tenue piccolo video-copia";
            riga.setAttribute("role", "status");
            video.insertAdjacentElement("afterend", riga);
        }
        riga.textContent = testo;
    };
    const togli = () => { if (riga) riga.remove(); riga = null; };
    const nonSiApre = async () => {
        const fileId = fileDi();
        if ((provate.get(fileId) || 0) >= 2 || fileId === null || fileId === undefined) {
            togli();
            if (alGuasto) alGuasto();
            return;
        }
        provate.set(fileId, (provate.get(fileId) || 0) + 1);
        const dove = video.currentTime || 0;
        const indirizzo = new URL(video.currentSrc || video.src, location.href);
        scrivi("Il video non si apre così com'è: preparo una copia che si vede.");
        try {
            await laCopia(fileId, sotto, scrivi);
        } catch (errore) {
            scrivi(errore.message);
            if (alGuasto) alGuasto(errore.message);
            return;
        }
        if (fileDi() !== fileId) return;
        togli();
        indirizzo.searchParams.set("copia", String(Date.now()));
        video.addEventListener("loadedmetadata", () => { if (dove) video.currentTime = dove; }, { once: true });
        video.src = indirizzo.pathname + indirizzo.search;
        video.load();
        if (poi) poi(video);
    };
    video.addEventListener("error", nonSiApre);
    const senzaImmagine = () => video.videoWidth === 0 && video.videoHeight === 0;
    video.addEventListener("loadedmetadata", () => { if (senzaImmagine()) nonSiApre(); });
    if (video.error || (video.readyState >= 1 && senzaImmagine())) queueMicrotask(nonSiApre);
    return video;
}
