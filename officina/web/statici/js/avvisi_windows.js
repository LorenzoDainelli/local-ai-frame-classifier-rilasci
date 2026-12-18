(() => {
    const OGNI = 5000;
    const CHIAVE = "avvisi-windows-ultimo";
    let barra;
    let ultimo = null;
    let giro = null;

    const ponte = () => window.pywebview && window.pywebview.api;

    function letto() {
        try {
            const valore = JSON.parse(localStorage.getItem(CHIAVE) || "null");
            return valore && typeof valore.numero === "number" ? valore : null;
        } catch (_) {
            return null;
        }
    }

    function scritto(giroDelServer, numero) {
        if (ultimo !== null && ultimo.giro === giroDelServer && ultimo.numero === numero) return;
        ultimo = { giro: giroDelServer, numero };
        try {
            localStorage.setItem(CHIAVE, JSON.stringify(ultimo));
        } catch (_) {
        }
    }

    function avanzamentoDi(lavori) {
        if (!Array.isArray(lavori) || !lavori.length) return null;
        const conNumero = lavori.find((l) => typeof l.percento === "number");
        return conNumero ? Math.max(0, Math.min(100, conNumero.percento)) : -1;
    }

    async function chiedi(indirizzo) {
        const risposta = await fetch(indirizzo, { cache: "no-store" });
        if (!risposta.ok) throw new Error(String(risposta.status));
        return risposta.json();
    }

    async function guardaLaBarra(api) {
        if (typeof api.avanzamento !== "function") return;
        const dati = await chiedi("/api/in-corso");
        const ora = avanzamentoDi(dati.lavori);
        if (ora === barra) return;
        barra = ora;
        await api.avanzamento(ora);
    }

    async function guardaGliAvvisi(api) {
        if (typeof api.avvisa !== "function") return;
        if (ultimo === null) ultimo = letto();
        const dati = await chiedi("/api/avvisi?dopo=" + (ultimo === null ? 0 : ultimo.numero));
        const nuovi = ultimo !== null && ultimo.giro === dati.giro ? dati.avvisi || [] : [];
        scritto(dati.giro, dati.ultimo);
        if (document.hasFocus()) return;
        for (const avviso of nuovi) await api.avvisa(avviso.titolo, avviso.testo);
    }

    async function passa() {
        const api = ponte();
        if (!api) return;
        for (const lavoro of [guardaLaBarra, guardaGliAvvisi]) {
            try {
                await lavoro(api);
            } catch (_) {
            }
        }
    }

    function parti() {
        if (giro !== null || !ponte()) return;
        passa();
        giro = setInterval(passa, OGNI);
    }

    function quandoPronto() {
        if (window.pywebview && window.pywebview.api) parti();
        else window.addEventListener("pywebviewready", parti, { once: true });
    }

    if (document.prerendering) {
        document.addEventListener("prerenderingchange", quandoPronto, { once: true });
    } else {
        quandoPronto();
    }

    window.avvisiWindows = { avanzamentoDi };
})();
