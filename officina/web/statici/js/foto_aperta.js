(() => {
    const latoDelloSchermo = Math.ceil(Math.max(screen.width, screen.height) * (window.devicePixelRatio || 1));
    if (latoDelloSchermo > 0) document.cookie = `lato_schermo=${latoDelloSchermo}; path=/; max-age=31536000; SameSite=Strict`;
    document.addEventListener("DOMContentLoaded", () => {
        const lastra = document.getElementById("lastra-principale");
        const senzaMisura = lastra && /^\/immagine\/\d+$/.exec(lastra.getAttribute("src") || "");
        if (senzaMisura && latoDelloSchermo > 0) lastra.src = `${senzaMisura[0]}?lato=${latoDelloSchermo}&luce=1`;
        const foto = lastra && /^\/immagine\/(\d+)/.exec(lastra.getAttribute("src") || "");
        if (!foto || lastra.complete) return;
        const basta = () => {
            lastra.classList.remove("in-arrivo");
            lastra.style.backgroundImage = "";
        };
        lastra.style.backgroundImage = `url("/miniatura/${foto[1]}")`;
        lastra.classList.add("in-arrivo");
        lastra.addEventListener("load", basta, { once: true });
        lastra.addEventListener("error", basta, { once: true });
    });
    const prepara = (indirizzo) => fetch(indirizzo, { priority: "low" })
        .then((risposta) => risposta.blob()).catch(() => { });
    window.addEventListener("load", async () => {
        const vicine = [...document.querySelectorAll("[data-prepara]")].map((segno) => segno.dataset.prepara);
        const scatto = /^\/scatto\/(\d+)/.exec(location.pathname);
        if (!scatto) return;
        if (versoDiAdesso < 0) vicine.reverse();
        for (const una of vicine) await prepara(una);
        const parametri = new URLSearchParams(location.search);
        parametri.set("verso", versoDiAdesso);
        try {
            const risposta = await fetch(`/api/scatto/${scatto[1]}/in-anticipo?${parametri}`, { priority: "low" });
            if (!risposta.ok) return;
            for (const una of (await risposta.json()).foto) await prepara(una);
        } catch (errore) { }
    });
    const fermo = () => (document.body && document.body.classList.contains("senza-movimento"))
        || matchMedia("(prefers-reduced-motion: reduce)").matches;
    const salta = (passaggio) => {
        passaggio.ready.catch(() => { });
        passaggio.skipTransition();
    };
    let ultima = null;
    const sfogliata = () => {
        try {
            const dato = JSON.parse(sessionStorage.getItem("mv.sfoglia") || "null");
            return dato && Date.now() - dato.quando < 4000 ? dato : null;
        } catch (errore) { return null; }
    };
    const versoDiAdesso = (sfogliata() || { verso: 1 }).verso;
    const laLastra = () => {
        const video = document.getElementById("lastra-video");
        return video && !video.hidden ? video : document.getElementById("lastra-principale");
    };
    document.addEventListener("click", (evento) => {
        const verso = evento.target.closest && evento.target.closest("[data-sfoglia]");
        if (verso) {
            try { sessionStorage.setItem("mv.sfoglia", JSON.stringify({ verso: Number(verso.dataset.sfoglia), quando: Date.now() })); } catch (errore) { }
        }
        const scheda = evento.target.closest && evento.target.closest(".scheda");
        const img = scheda && scheda.querySelector(".immagine img");
        ultima = img ? { img, quando: Date.now() } : null;
    }, true);
    window.addEventListener("pageswap", (evento) => {
        if (!evento.viewTransition) return;
        const voce = evento.activation && evento.activation.entry;
        const verso = voce ? new URL(voce.url) : null;
        const va = verso && /^\/scatto\/\d+/.test(verso.pathname);
        if (!fermo() && va && ultima && Date.now() - ultima.quando < 4000 && ultima.img.isConnected && ultima.img.complete) {
            ultima.img.style.viewTransitionName = "foto-aperta";
            try { sessionStorage.setItem("mv.foto", "1"); } catch (errore) { }
            return;
        }
        const lastra = laLastra();
        if (!fermo() && va && lastra && sfogliata() && /^\/scatto\/\d+/.test(location.pathname)) {
            lastra.style.viewTransitionName = "foto-sfoglia";
            return;
        }
        salta(evento.viewTransition);
    });
    window.addEventListener("pagereveal", (evento) => {
        if (!evento.viewTransition) return;
        let dalla = false;
        try { dalla = sessionStorage.getItem("mv.foto") === "1"; sessionStorage.removeItem("mv.foto"); } catch (errore) { }
        const sfoglia = sfogliata();
        try { sessionStorage.removeItem("mv.sfoglia"); } catch (errore) { }
        const grande = document.getElementById("lastra-principale");
        if (sfoglia && !fermo() && laLastra()) {
            const lastra = laLastra();
            const radice = document.documentElement;
            const classi = ["mv-sfoglia-A", sfoglia.verso > 0 ? "mv-sfoglia-avanti" : "mv-sfoglia-indietro"];
            radice.classList.add(...classi);
            lastra.style.viewTransitionName = "foto-sfoglia";
            evento.viewTransition.finished.finally(() => {
                lastra.style.viewTransitionName = "";
                radice.classList.remove(...classi);
            });
            return;
        }
        if (fermo() || !dalla || !grande) { salta(evento.viewTransition); return; }
        grande.style.viewTransitionName = "foto-aperta";
        evento.viewTransition.finished.finally(() => { grande.style.viewTransitionName = ""; });
    });
})();
