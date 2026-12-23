const SENZA_CHIEDERE = ["/blocco", "/schermo/coperta"];
const NON_ESCONO = "[data-apri-albero], [data-apri-lente], [data-apri-novita], [data-senza-attesa]";
const SEGNO = "uscita-guardata";

const ASPETTA = 1500;

export function chiediPrimaDiUscire({ siPerde, velo, testo, resta, esci, casa, primaDiAndare }) {
    let libero = false;
    let dopo = null;
    let guardia = Boolean(history.state && history.state[SEGNO]);
    let ultimoModulo = null;

    const inPericolo = () => !libero && Boolean(siPerde());

    function chiediSe(azione) {
        dopo = azione;
        testo.textContent = siPerde();
        velo.hidden = false;
        resta.focus();
    }

    function eUnUscita(link) {
        if (!link || link.target || link.hasAttribute("download") || link.matches(NON_ESCONO)) return false;
        const meta = new URL(link.href, location.href);
        if (meta.origin !== location.origin) return false;
        return meta.pathname !== location.pathname || meta.search !== location.search;
    }

    function rifai(evento) {
        const meta = evento.destination;
        if (evento.navigationType === "reload") return () => location.reload();
        if (evento.formData && ultimoModulo) {
            const { modulo, tasto } = ultimoModulo;
            return () => modulo.requestSubmit(tasto || undefined);
        }
        return () => { location.href = meta.url; };
    }

    function indietro() {
        const voce = window.navigation?.currentEntry;
        if (voce && voce.index < 2) location.href = casa();
        else history.go(-2);
    }

    window.addEventListener("click", (evento) => {
        if (evento.button !== 0 || evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) return;
        const link = evento.target instanceof Element ? evento.target.closest("a[href]") : null;
        if (!eUnUscita(link) || !inPericolo()) return;
        evento.preventDefault();
        evento.stopImmediatePropagation();
        chiediSe(() => link.click());
    }, true);

    window.addEventListener("keydown", (evento) => {
        const ricarica = evento.key === "F5" || evento.key === "BrowserRefresh"
            || ((evento.ctrlKey || evento.metaKey) && !evento.altKey && evento.key.toLowerCase() === "r");
        if (!ricarica || !inPericolo()) return;
        evento.preventDefault();
        evento.stopImmediatePropagation();
        if (velo.hidden) chiediSe(() => location.reload());
    }, true);

    window.addEventListener("submit", (evento) => {
        ultimoModulo = { modulo: evento.target, tasto: evento.submitter };
    }, true);

    window.navigation?.addEventListener("navigate", (evento) => {
        if (evento.destination.sameDocument || evento.downloadRequest !== null || !inPericolo()) return;
        const meta = new URL(evento.destination.url);
        if (SENZA_CHIEDERE.includes(meta.pathname)) {
            libero = true;
            return;
        }
        if (!evento.cancelable || meta.origin !== location.origin) return;
        evento.preventDefault();
        chiediSe(rifai(evento));
    });

    window.addEventListener("popstate", (evento) => {
        if (!guardia || (evento.state && evento.state[SEGNO])) return;
        if (!inPericolo()) {
            guardia = false;
            history.back();
            return;
        }
        history.forward();
        chiediSe(indietro);
    });

    window.addEventListener("beforeunload", (evento) => {
        if (!inPericolo()) return;
        evento.preventDefault();
        evento.returnValue = "";
    });

    resta.addEventListener("click", () => {
        dopo = null;
        velo.hidden = true;
    });
    esci.addEventListener("click", async () => {
        const fai = dopo;
        dopo = null;
        libero = true;
        await Promise.race([primaDiAndare?.(), new Promise((basta) => { setTimeout(basta, ASPETTA); })]);
        velo.hidden = true;
        fai?.();
    });

    return {
        cambiato() {
            if (guardia || !inPericolo()) return;
            history.pushState({ ...history.state, [SEGNO]: true }, "");
            guardia = true;
        },
    };
}
