from __future__ import annotations

import random
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

STATICI = Path(__file__).resolve().parent.parent / "officina" / "web" / "statici"

PAGINA = """<!doctype html><html><head><style>
body { font: 13px sans-serif; }
.didascalia { height: 46px; display: flex; align-items: center; gap: 6px;
  flex-wrap: nowrap; overflow: hidden; min-width: 0; padding: 0 8px; }
.pillola, .altre { flex: none; padding: 0 8px; white-space: nowrap; }
.pillola.sola { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
</style></head><body><div id="vecchie"></div><div id="nuove"></div>
<script>
window.stringiUnaAllaVolta = function (didascalia) {
    const pillole = [...didascalia.querySelectorAll(".pillola")];
    pillole[0]?.classList.toggle("sola", pillole.length === 1);
    if (pillole.length < 2) return;
    didascalia.querySelector(".altre")?.remove();
    pillole.forEach((pillola) => { pillola.hidden = false; });
    const altre = document.createElement("span");
    altre.className = "nessuna altre";
    didascalia.append(altre);
    const tutte = Number(didascalia.dataset.tutte || pillole.length);
    const fuori = () => didascalia.scrollWidth > didascalia.clientWidth + 1;
    let visibili = pillole.length;
    altre.hidden = tutte === visibili;
    altre.textContent = `+${tutte - visibili}`;
    while (visibili > 1 && fuori()) {
        visibili -= 1;
        pillole[visibili].hidden = true;
        altre.hidden = false;
        altre.textContent = `+${tutte - visibili}`;
    }
    pillole[0].classList.toggle("sola", visibili === 1);
    if (altre.hidden) altre.remove();
};
</script></body></html>"""

CONFRONTA = """async (casi) => {
    const { stringi } = await import("/statici/js/griglia.js");
    const costruisci = (dove) => casi.map((caso) => {
        const d = document.createElement("div");
        d.className = "didascalia";
        d.style.width = caso.larga + "px";
        if (caso.tutte !== null) d.dataset.tutte = String(caso.tutte);
        caso.nomi.forEach((nome, n) => {
            const p = document.createElement("span");
            p.className = "pillola";
            p.textContent = nome;
            if (caso.nascoste.includes(n)) p.hidden = true;
            d.append(p);
        });
        if (caso.vecchieAltre) {
            const a = document.createElement("span");
            a.className = "nessuna altre";
            a.textContent = "+9";
            d.append(a);
        }
        dove.append(d);
        return d;
    });
    const vecchie = costruisci(document.getElementById("vecchie"));
    const nuove = costruisci(document.getElementById("nuove"));
    vecchie.forEach(window.stringiUnaAllaVolta);
    vecchie.forEach(window.stringiUnaAllaVolta);
    stringi(nuove);
    stringi(nuove);
    return [vecchie.map((d) => d.outerHTML), nuove.map((d) => d.outerHTML)];
}"""


def _casi(seme: int) -> list[dict]:
    caso = random.Random(seme)
    parole = ["mare", "montagna", "una cosa con un nome molto lungo davvero", "gatto",
              "x", "festa di compleanno", "neve", "tramonto sul lago", "bici", "città"]
    casi = []
    for _ in range(40):
        quante = caso.choice([0, 1, 2, 2, 3, 4, 6, 9])
        nomi = [caso.choice(parole) for _ in range(quante)]
        tutte = caso.choice([None, quante, quante + caso.randint(1, 30)])
        nascoste = [n for n in range(quante) if caso.random() < 0.2]
        casi.append({"larga": caso.randint(60, 520), "nomi": nomi, "tutte": tutte,
                     "nascoste": nascoste, "vecchieAltre": caso.random() < 0.3})
    return casi


@pytest.fixture(scope="module")
def pagina():
    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        pagina = browser.new_page(viewport={"width": 1280, "height": 900})
        errori: list[str] = []
        pagina.on("pageerror", lambda e: errori.append(str(e)))

        def passa(rotta):
            percorso = rotta.request.url.replace("http://prova", "")
            if percorso.startswith("/statici/"):
                file = STATICI / percorso.removeprefix("/statici/").split("?")[0]
                rotta.fulfill(status=200, body=file.read_bytes(),
                              headers={"content-type": "text/javascript"})
            elif percorso in ("/", ""):
                rotta.fulfill(status=200, body=PAGINA, headers={"content-type": "text/html"})
            else:
                rotta.fulfill(status=404, body="")

        pagina.route("http://prova/**", passa)
        pagina.goto("http://prova/", wait_until="load")
        pagina.errori = errori
        yield pagina
        browser.close()


@pytest.mark.parametrize("seme", range(12))
def test_tutte_insieme_come_una_alla_volta(pagina, seme):
    pagina.evaluate("""() => {
        document.getElementById("vecchie").replaceChildren();
        document.getElementById("nuove").replaceChildren();
    }""")
    vecchie, nuove = pagina.evaluate(CONFRONTA, _casi(seme))
    assert nuove == vecchie
    assert pagina.errori == []


def test_le_lunghe_si_stringono_davvero(pagina):
    casi = [{"larga": 120, "nomi": ["festa di compleanno"] * 5, "tutte": 12,
             "nascoste": [], "vecchieAltre": False}]
    _, nuove = pagina.evaluate(CONFRONTA, casi)
    assert "+11" in nuove[0]
    assert nuove[0].count("hidden") >= 4
