from __future__ import annotations

import pytest

from officina.volti import rilevatore
from officina.volti.rilevatore import Faccia


def _dove_e_il_bianco(immagine):
    import numpy

    pixel = numpy.asarray(immagine.convert("L"))
    righe, colonne = numpy.nonzero(pixel)
    alta, larga = pixel.shape
    return (colonne.min() / larga, righe.min() / alta,
            (colonne.max() + 1 - colonne.min()) / larga,
            (righe.max() + 1 - righe.min()) / alta)


def _foto_col_volto():
    from PIL import Image

    foto = Image.new("L", (300, 200))
    foto.paste(255, (40, 30, 90, 100))
    return foto


class _VedeSoloDritto:
    def __init__(self, giusta):
        self.giusta = giusta
        self.guardate = 0
        self.scartate = []

    def guarda(self, immagine):
        self.guardate += 1
        assert self.guardate == 1 or self.scartate is None
        if immagine.size != self.giusta:
            return []
        return [Faccia(_dove_e_il_bianco(immagine), 0.9, 0.5, [1.0])]


@pytest.mark.parametrize("gradi", rilevatore.GIRATE)
def test_il_riquadro_girato_resta_sopra_il_volto(gradi):
    foto = _foto_col_volto()
    vero = _dove_e_il_bianco(foto)
    girata = rilevatore.gira(foto, gradi)
    assert [round(v, 6) for v in rilevatore.girato(vero, gradi)] == [
        round(v, 6) for v in _dove_e_il_bianco(girata)]


@pytest.mark.parametrize("gradi", rilevatore.GIRATE)
def test_il_volto_trovato_nella_foto_girata_torna_al_suo_posto(gradi):
    dritta = _foto_col_volto()
    storta = rilevatore.gira(dritta, (360 - gradi) % 360)
    finto = _VedeSoloDritto(dritta.size if gradi != 180 else None)
    if gradi == 180:
        class _Capovolto(_VedeSoloDritto):
            def guarda(self, immagine):
                self.guardate += 1
                if self.guardate != 3:
                    return []
                return [Faccia(_dove_e_il_bianco(immagine), 0.9, 0.5, [1.0])]
        finto = _Capovolto(None)
    facce = rilevatore.guarda_anche_girata(finto, storta)
    assert len(facce) == 1
    assert [round(v, 6) for v in facce[0].riquadro] == [
        round(v, 6) for v in _dove_e_il_bianco(storta)]
    assert (facce[0].nitidezza, facce[0].impronta) == (0.5, [1.0])
    assert finto.guardate == 4 and finto.scartate == []


def test_se_trova_gia_un_volto_non_gira_la_foto():
    foto = _foto_col_volto()
    finto = _VedeSoloDritto(foto.size)
    assert len(rilevatore.guarda_anche_girata(finto, foto)) == 1
    assert finto.guardate == 1


def test_fra_le_girate_vince_quella_con_piu_volti():
    from PIL import Image

    class Contato:
        scartate = None

        def __init__(self):
            self.giro = 0

        def guarda(self, immagine):
            self.giro += 1
            quanti = {1: 0, 2: 1, 3: 2, 4: 2}[self.giro]
            sicurezza = 0.7 if self.giro == 3 else 0.8
            return [Faccia((0.1 * n, 0.1, 0.1, 0.1), sicurezza) for n in range(quanti)]

    facce = rilevatore.guarda_anche_girata(Contato(), Image.new("RGB", (40, 30)))
    assert [f.sicurezza for f in facce] == [0.8, 0.8]
    assert facce[0].riquadro == pytest.approx(rilevatore.girato((0.0, 0.1, 0.1, 0.1), 90))
