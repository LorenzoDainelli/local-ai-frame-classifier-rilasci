from __future__ import annotations

import pytest

from officina.ritocco import correttore

torch = pytest.importorskip("torch")


def test_quello_che_corregge_puo_solo_togliere_e_mai_svuotare():
    class _Rete:

        def __init__(self, valore):
            self.valore = valore

        def __call__(self, dati):
            fuori = torch.full((1, 1, correttore.LATO, correttore.LATO), 9.0)
            fuori[..., :int(correttore.LATO * self.valore), :] = -9.0
            return fuori

    bassa = torch.full((2, 1, 288, 288), -5.0)
    bassa[:, :, 100:200, 120:180] = 5.0
    viste = [torch.zeros(1, 1, 288, 288), torch.zeros(1, 1, 144, 144)]
    uno = [torch.zeros(1), torch.zeros(1)], [torch.ones(1), torch.ones(1)]
    fuori = correttore.Correttore(_Rete(0.4), *uno).correggi(viste, bassa)
    assert (fuori[0] <= bassa[0]).all() and torch.equal(fuori[1], bassa[1])
    assert 0 < int((fuori[0] > 0).sum()) < int((bassa[0] > 0).sum())
    troppo = correttore.Correttore(_Rete(1.0), *uno)
    assert troppo.correggi(viste, bassa) is bassa and troppo.lasciati == 1
    vuota = torch.full((1, 1, 288, 288), -5.0)
    assert troppo.correggi(viste, vuota) is vuota


def test_impara_dove_finisce_un_oggetto_che_non_ha_bordo_sopra():
    y = torch.arange(288.0)[:, None].expand(288, 288)
    x = torch.arange(288.0)[None].expand(288, 288)

    def quadro(cx, cy):
        corpo = ((x - cx).abs() < 30) & (y > cy - 90) & (y < cy + 30)
        segno = ((x - cx).abs() < 8) & (y > cy - 10) & (y < cy + 10)
        vista = torch.stack([corpo.float(), segno.float()])[None]
        return ([vista, vista[..., ::2, ::2]], (corpo & (y > cy - 30)).float()[None, None],
                corpo.float()[None, None])

    impara = [quadro(cx, cy) for cx, cy in ((90, 130), (150, 180), (200, 150), (120, 220))]
    fatto = correttore.allena([v for v, _, _ in impara], torch.cat([g for _, g, _ in impara]))
    viste, giusta, larga = quadro(170, 200)
    dopo = fatto.correggi(viste, larga * 16 - 8) > 0
    area = giusta.sum()
    assert float((larga * (1 - giusta)).sum() / area) > 0.9
    assert float((dopo * (1 - giusta)).sum() / area) < 0.05
    assert float((giusta * ~dopo).sum() / area) < 0.03
    assert correttore.allena([v for v, _, _ in impara[:1]], impara[0][1]) is None
    assert correttore.allena([v for v, _, _ in impara], torch.cat([g for _, g, _ in impara]),
                             lambda: True) is None


def test_il_gancio_corregge_solo_il_seguito_e_poi_sparisce():
    class _Modello:

        image_size = 1008

        def _forward_sam_heads(self, viste, **altro):
            return {"low_res_masks": torch.ones(1, 1, 288, 288), "high_res_masks": "di prima",
                    "obj_ptr": "suo"}

    class _Meta:

        def correggi(self, viste, bassa):
            fuori = bassa.clone()
            fuori[..., :144, :] = -1.0
            return fuori

    modello = _Modello()
    correttore.aggancia(modello, _Meta())
    fuori = modello._forward_sam_heads(None, propagation_high_res_features=["viste"])
    assert fuori["obj_ptr"] == "suo" and fuori["high_res_masks"].shape == (1, 1, 1008, 1008)
    assert int((fuori["high_res_masks"] > 0).sum()) == 1008 * 504
    clic = modello._forward_sam_heads(None, propagation_high_res_features=["viste"],
                                      point_inputs={})
    assert clic["high_res_masks"] == "di prima"
    correttore.aggancia(modello, None)
    assert "_forward_sam_heads" not in vars(modello)


def test_il_prudente_vota_taglia_e_lascia_stare_la_memoria():
    class _Parere:

        def __init__(self, quanto):
            self.quanto = quanto

        def parere(self, viste, sopra):
            fuori = torch.full((1, 1, 288, 288), 9.0)
            fuori[..., :140, :] = self.quanto
            return fuori

    bassa = torch.full((1, 1, 288, 288), -5.0)
    bassa[:, :, 100:200, 120:180] = 5.0
    prudente = correttore.Prudente([_Parere(-1.0), _Parere(-5.0)], (0.0, 2.0, 4.0))
    poco, medio, tanto = prudente.tagli([], bassa)
    assert int((bassa > 0).sum()) == 6000
    assert int((medio > 0).sum()) < 3700 and torch.equal(poco > 0, medio > 0)
    assert (medio[..., 145:200, 120:180] > 0).all() and torch.equal(tanto, bassa)

    class _Modello:

        def _forward_sam_heads(self, viste, **altro):
            return {"low_res_masks": bassa}

    modello = _Modello()
    correttore.aggancia_prudente(modello, prudente)
    fuori = modello._forward_sam_heads(None, propagation_high_res_features=["viste"])
    assert torch.equal(fuori["low_res_masks"], bassa)
    assert len(prudente.prendi()) == 3 and prudente.prendi() is None
    correttore.aggancia_prudente(modello, None)
    assert "_forward_sam_heads" not in vars(modello)
    piena = torch.nn.functional.interpolate(bassa, size=(576, 576), mode="bilinear")
    from types import SimpleNamespace

    from officina.ritocco import maschere, segui

    prudente.ultimi = prudente.tagli([], bassa)
    filmato = SimpleNamespace(larghezza=576, altezza=576)
    intera = maschere.comprimi((piena[0, 0] > 0).numpy(), (0, 0), 576, 576)
    voci = segui._ritagliate(prudente, intera, piena, filmato)
    aree = [int(maschere.apri(voce).maschera.sum()) for voce in voci]
    assert aree[0] == aree[1] < aree[2] == int((piena > 0).sum())
    assert segui._ritagliate(prudente, intera, piena, filmato) == (intera,) * 3


def test_il_prudente_dentro_passa_a_sam_la_sagoma_gia_tagliata():
    class _Parere:

        def parere(self, viste, sopra):
            fuori = torch.full((1, 1, 288, 288), 9.0)
            fuori[..., :140, :] = -5.0
            return fuori

    class _Modello:

        image_size = 1008

        def __init__(self, bassa):
            self.bassa = bassa

        def _forward_sam_heads(self, viste, **altro):
            return {"low_res_masks": self.bassa, "high_res_masks": "di prima", "obj_ptr": "suo"}

    bassa = torch.full((1, 1, 288, 288), -5.0)
    bassa[:, :, 100:200, 120:180] = 5.0
    prudente = correttore.Prudente([_Parere(), _Parere()], (2.0,))
    modello = _Modello(bassa)
    correttore.aggancia(modello, prudente)
    fuori = modello._forward_sam_heads(None, propagation_high_res_features=["viste"])
    assert int((fuori["low_res_masks"] > 0).sum()) < 3700 and int((bassa > 0).sum()) == 6000
    assert fuori["high_res_masks"].shape == (1, 1, 1008, 1008) and fuori["obj_ptr"] == "suo"
    assert int((fuori["low_res_masks"][..., :139, :] > 0).sum()) <= 2
    assert int((fuori["high_res_masks"][..., :470, :] > 0).sum()) < 40
    modello.bassa = torch.where(torch.arange(288)[:, None] < 145, -5.0, bassa)
    intera = modello._forward_sam_heads(None, propagation_high_res_features=["viste"])
    assert intera["high_res_masks"] == "di prima"
