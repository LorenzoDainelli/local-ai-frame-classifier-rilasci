(() => {
    const CHIAVE = "sul-posto";
    const VALE_PER = 15000;
    const POSTI = "torna.posti";
    const FINE = "pagina-intera";

    const percorso = (indirizzo) => {
        const meta = new URL(indirizzo, location.href);
        return meta.pathname + meta.search;
    };
    const qui = () => location.pathname + location.search;

    function leggi(chiave) {
        try {
            return JSON.parse(sessionStorage.getItem(chiave) || "null");
        } catch (_) {
            return null;
        }
    }

    function restaQui() {
        const arrivo = window.navigation && navigation.activation;
        if (arrivo && arrivo.from && arrivo.from.url && percorso(arrivo.from.url) === qui()
                && arrivo.navigationType !== "traverse") return true;
        const segno = leggi(CHIAVE);
        return Boolean(segno && segno.da === qui() && Date.now() - segno.quando < VALE_PER);
    }

    const fermo = restaQui();
    try {
        sessionStorage.removeItem(CHIAVE);
    } catch (_) {
    }
    if (fermo) {
        document.documentElement.dataset.sulPosto = "1";
        const attesa = document.createElement("link");
        attesa.rel = "expect";
        attesa.href = "#" + FINE;
        attesa.setAttribute("blocking", "render");
        document.head.append(attesa);
    }

    function trova(cammino) {
        if (cammino.startsWith("#")) return document.getElementById(cammino.slice(1));
        const [selettore, numero] = cammino.split("@");
        try {
            return document.querySelectorAll(selettore)[Number(numero)] || null;
        } catch (_) {
            return null;
        }
    }

    function rimetti() {
        const posto = (leggi(POSTI) || {})[qui()];
        if (!posto) return;
        (posto.scorrono || []).forEach(([dove, alto, lato]) => {
            const el = trova(dove);
            if (el && !el.classList.contains("griglia")) {
                el.scrollTop = alto;
                el.scrollLeft = lato;
            }
        });
        if (posto.y || posto.x) scrollTo(posto.x, posto.y);
    }

    window.addEventListener("pagereveal", (evento) => {
        if (!fermo) return;
        rimetti();
        if (!evento.viewTransition) return;
        evento.viewTransition.ready.catch(() => {});
        evento.viewTransition.skipTransition();
    });

    function libera(modulo, tasto) {
        delete modulo.dataset.inviato;
        if (!tasto) return;
        tasto.classList.remove("sta-partendo");
        tasto.removeAttribute("aria-busy");
    }

    document.addEventListener("submit", (evento) => {
        const modulo = evento.target;
        if (!(modulo instanceof HTMLFormElement) || modulo.target) return;
        if ((modulo.getAttribute("method") || "get").toLowerCase() !== "post") return;
        if (new URL(modulo.action, location.href).origin !== location.origin) return;
        if (modulo.dataset.inviato) {
            evento.preventDefault();
            return;
        }
        const tasto = evento.submitter instanceof HTMLElement ? evento.submitter : null;
        setTimeout(() => {
            if (evento.defaultPrevented) return;
            modulo.dataset.inviato = "1";
            if (tasto) {
                tasto.classList.add("sta-partendo");
                tasto.setAttribute("aria-busy", "true");
            }
            try {
                sessionStorage.setItem(CHIAVE, JSON.stringify({ da: qui(), quando: Date.now() }));
            } catch (_) {
            }
            setTimeout(() => libera(modulo, tasto), VALE_PER);
            window.addEventListener("pageshow", () => libera(modulo, tasto), { once: true });
        }, 0);
    });
})();
