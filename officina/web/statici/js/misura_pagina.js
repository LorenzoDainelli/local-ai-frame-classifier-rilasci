const pagina = document.querySelector("script[data-misura]")?.dataset.misura;
const DOPO_IL_CARICAMENTO_MS = 3000;
const blocchi = { totale: 0, quanti: 0, piuLungo: 0 };

try {
    new PerformanceObserver((elenco) => {
        for (const voce of elenco.getEntries()) {
            blocchi.totale += voce.duration;
            blocchi.quanti += 1;
            blocchi.piuLungo = Math.max(blocchi.piuLungo, voce.duration);
        }
    }).observe({ type: "longtask", buffered: true });
} catch (e) {
    blocchi.quanti = 0;
}

function manda() {
    const viaggio = performance.getEntriesByType("navigation")[0];
    const misura = {
        pagina,
        caricata_ms: Math.round(viaggio ? viaggio.loadEventStart : performance.now()),
        blocchi_ms: Math.round(blocchi.totale),
        blocchi: blocchi.quanti,
        blocco_piu_lungo_ms: Math.round(blocchi.piuLungo),
        immagini: document.images.length,
    };
    fetch("/api/tempi/pagina", {
        method: "POST",
        headers: { "content-type": "application/json", accept: "application/json" },
        body: JSON.stringify(misura),
        keepalive: true,
    }).catch(() => {});
}

if (pagina) {
    const parti = () => setTimeout(manda, DOPO_IL_CARICAMENTO_MS);
    if (document.readyState === "complete") parti();
    else window.addEventListener("load", parti, { once: true });
}
