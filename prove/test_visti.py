from __future__ import annotations

import threading

import pytest

from officina.ritocco import segui, visti

torch = pytest.importorskip("torch")
GB = visti.GB


class Annidato:

    def __init__(self, tensors, mask):
        self.tensors = tensors
        self.mask = mask


class Modello:

    def __init__(self):
        self.guardati: list[int] = []

    def forward_image(self, indice):
        self.guardati.append(indice)
        seme = torch.Generator().manual_seed(indice)
        fuori = {}
        for nome in ("interactive", "sam2_backbone_out"):
            fuori[nome] = {
                "vision_features": torch.rand(4, 8, generator=seme).to(torch.bfloat16),
                "backbone_fpn": [Annidato(torch.rand(1, 4, n, n, generator=seme).to(
                    torch.bfloat16), None) for n in (8, 4)],
                "vision_pos_enc": [torch.full((1, 4, n, n), 0.25) for n in (8, 4)]}
        return fuori

    def _get_image_feature(self, stato, indice, quanti):
        immagine, uscite = stato["cached_features"].get(indice, (None, None))
        if uscite is None:
            immagine = stato["images"][indice].float().unsqueeze(0)
            uscite = self.forward_image(indice)
            stato["cached_features"] = {indice: (immagine, uscite)}
        return immagine, uscite


class Quadri:

    def __init__(self, quanti=30):
        self.quanti = quanti
        self.letti: list[int] = []

    def __len__(self):
        return self.quanti

    def __getitem__(self, indice):
        self.letti.append(indice)
        seme = torch.Generator().manual_seed(1000 + indice)
        return torch.rand(3, 6, 6, generator=seme).to(torch.float16)


def _uguali(uno, altro) -> bool:
    if isinstance(uno, dict):
        return uno.keys() == altro.keys() and all(_uguali(uno[k], altro[k]) for k in uno)
    if isinstance(uno, (list, tuple)):
        return len(uno) == len(altro) and all(map(_uguali, uno, altro))
    if isinstance(uno, Annidato):
        return _uguali(uno.tensors, altro.tensors) and uno.mask is altro.mask is None
    return uno.dtype == altro.dtype and torch.equal(uno, altro)


def _stato(memoria, quadri):
    return {"cached_features": {}, "images": quadri, visti.NELLO_STATO: memoria}


@pytest.fixture
def modello():
    return visti.ricorda_cio_che_vede(Modello())


def _memoria(libera=64 * GB, gruppo=0, fissi=()):
    memoria = visti.Visti(lambda: libera)
    memoria.comincia("video", "cpu", visti.opzione(gruppo, fissi))
    return memoria


def test_il_secondo_passaggio_non_guarda_piu_e_da_numeri_identici(modello):
    memoria = _memoria()
    prima, dopo = _stato(memoria, Quadri()), _stato(memoria, Quadri())
    primi = [modello._get_image_feature(prima, f, 1) for f in range(10)]
    assert modello.guardati == list(range(10))
    secondi = [modello._get_image_feature(dopo, f, 1) for f in reversed(range(10))][::-1]
    assert modello.guardati == list(range(10)) and dopo["images"].letti == []
    assert _uguali(primi, secondi)
    assert memoria.presi == 10


def test_chi_cambia_i_numeri_non_rovina_quelli_tenuti(modello):
    memoria = _memoria()
    modello._get_image_feature(_stato(memoria, Quadri()), 3, 1)
    immagine, uscite = modello._get_image_feature(_stato(memoria, Quadri()), 3, 1)
    uscite["interactive"]["backbone_fpn"][0].tensors.zero_()
    immagine.zero_()
    pulito = Modello()._get_image_feature({"cached_features": {}, "images": Quadri()}, 3, 1)
    assert _uguali(modello._get_image_feature(_stato(memoria, Quadri()), 3, 1), pulito)


def test_senza_memoria_nello_stato_fa_come_prima(modello):
    for _ in range(2):
        modello._get_image_feature({"cached_features": {}, "images": Quadri()}, 3, 1)
    assert modello.guardati == [3, 3]


def test_al_giro_dopo_restano_solo_le_tue_e_un_altro_video_svuota(modello):
    memoria = _memoria(fissi=(2,))
    for f in range(5):
        modello._get_image_feature(_stato(memoria, Quadri()), f, 1)
    memoria.comincia("video", "cpu", visti.opzione(0, (2,)))
    assert all(f in memoria for f in range(5))
    memoria.comincia("video", "cpu", visti.opzione(1, (2,)))
    assert [f for f in range(5) if f in memoria] == [2]
    memoria.comincia("altro", "cpu", visti.opzione(1, (2,)))
    assert 2 not in memoria and memoria.peso == 0


@pytest.mark.parametrize("libera", [0, None, 6 * GB, visti.DA_LASCIARE_LIBERA])
def test_con_poca_ram_non_tiene_niente_ma_funziona(modello, libera):
    memoria = _memoria(libera)
    for _ in range(2):
        modello._get_image_feature(_stato(memoria, Quadri()), 1, 1)
    assert memoria.peso == 0 and modello.guardati == [1, 1]


def test_se_la_ram_finisce_a_meta_smette_di_aggiungere(modello):
    libera = [64 * GB]
    memoria = visti.Visti(lambda: libera[0])
    memoria.comincia("video", "cpu", visti.opzione(0, ()))
    modello._get_image_feature(_stato(memoria, Quadri()), 1, 1)
    libera[0] = GB
    modello._get_image_feature(_stato(memoria, Quadri()), 2, 1)
    assert 1 in memoria and 2 not in memoria


def test_il_posto_ha_un_tetto():
    assert visti.posto(None) == visti.posto(visti.DA_LASCIARE_LIBERA) == 0
    assert visti.posto(500 * GB) == visti.AL_MASSIMO
    assert visti.quanti_ci_stanno(32 * GB) == visti.AL_MASSIMO // visti.PESO_DI_UN_FOTOGRAMMA


@pytest.mark.parametrize("ordine", [range(30), range(29, -1, -1), [5, 6, 7, 2, 1, 0, 20, 21]])
def test_i_fotogrammi_in_anticipo_sono_quelli_giusti(ordine):
    avanti = visti.InAnticipo(Quadri())
    assert all(torch.equal(avanti[f], Quadri()[f]) for f in ordine)


def test_in_anticipo_salta_quelli_gia_visti():
    quadri = Quadri()
    avanti = visti.InAnticipo(quadri, lambda f: f != 4)
    avanti[3]
    avanti[4]
    assert set(quadri.letti) == {3, 4}


def test_un_guasto_nel_fotogramma_in_anticipo_esce_quando_tocca_a_lui():
    class Rotti(Quadri):

        def __getitem__(self, indice):
            if indice == 2:
                raise OSError("rotto")
            return super().__getitem__(indice)

    avanti = visti.InAnticipo(Rotti())
    assert avanti[0] is not None and avanti[1] is not None
    with pytest.raises(OSError):
        avanti[2]


def test_il_seguito_normale_non_tiene_niente(tmp_path):
    seguitore = segui.Seguitore(tmp_path)
    seguitore._tieni_i_visti("video", visti.opzione(0, ()))
    assert seguitore._ricorda_i_visti
    seguitore._tieni_i_visti("video", None)
    assert not seguitore._ricorda_i_visti and seguitore._visti.peso == 0
    assert threading.active_count() < 50
