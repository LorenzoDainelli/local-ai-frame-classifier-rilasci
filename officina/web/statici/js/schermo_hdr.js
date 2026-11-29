const dove = document.querySelector("[data-schermo-hdr]");

const scrivi = () => {
    const hdr = window.matchMedia("(dynamic-range: high)").matches;
    const prova = document.createElement("video");
    const hevc = Boolean(prova.canPlayType('video/mp4; codecs="hvc1.2.4.L153.B0"'));
    dove.textContent = (hdr ? "HDR: sì, acceso." : "HDR: no, spento o non c'è.")
        + " " + (hevc ? "Video dell'iPhone: li apre così come sono."
                      : "Video dell'iPhone: non li apre da sola, serve la copia.");
};

if (dove) {
    scrivi();
    window.matchMedia("(dynamic-range: high)").addEventListener("change", scrivi);
}
