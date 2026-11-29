from __future__ import annotations

import pytest

from prove.test_etichetta_riga_in_alto import SCHERMI, _apri, cliente, navigatore  # noqa: F401


@pytest.mark.parametrize("schermo", SCHERMI, ids=lambda s: f"{s['width']}")
def test_foto(navigatore, cliente, schermo):  # noqa: F811
    pagina, errori = _apri(navigatore, cliente, schermo)
    pagina.wait_for_timeout(800)
    pagina.screenshot(path=f"/tmp/claude-0/-home-user-Local-AI-Frame-Classifier/a350d3d4-fe65-5a2c-8fc6-0c3d565e2496/scratchpad/etichetta-{schermo['width']}.png")
    print(errori)
    print(pagina.evaluate("""() => [...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length && e.getBoundingClientRect().top < 140 && e.children.length===0 && e.textContent.trim()).map(e=>e.className+': '+e.textContent.trim().slice(0,40)+' @'+Math.round(e.getBoundingClientRect().left)+','+Math.round(e.getBoundingClientRect().top)).slice(0,60)"""))
    pagina.close()
