from __future__ import annotations

import itertools
import json
import struct
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from officina.miglioria import precarico, ram_fissata

MIB = 2 ** 20
H, M = 3072, 12288
DOPPIO = [x * 2 for x in [6 * H * H, 6 * H, 3 * H * H, 3 * H, 128, 128, H * H, H, M * H, M,
                          H * M, H] * 2]
SINGOLO = [x * 2 for x in [(3 * H + M) * H, 3 * H + M, H * (H + M), H, 128, 128, 3 * H * H,
                           3 * H]]


def _potenza(numero: int) -> bool:
    return numero > 0 and numero & (numero - 1) == 0


def _controlla(misure: list[int]) -> list[int]:
    capienze, posti = ram_fissata.scaffali(misure)
    assert all(_potenza(capienza) for capienza in capienze)
    occupati: dict[int, list] = {}
    for misura, (mensola, da) in zip(misure, posti, strict=True):
        assert da % ram_fissata.ALLINEA == 0
        assert da + misura <= capienze[mensola]
        occupati.setdefault(mensola, []).append((da, da + ram_fissata.allinea(misura)))
    for pezzi in occupati.values():
        pezzi.sort()
        assert all(prima[1] <= dopo[0] for prima, dopo in itertools.pairwise(pezzi))
    return capienze


def test_un_peso_solo_prende_la_potenza_di_due_sopra():
    assert ram_fissata.scaffali([75 * MIB]) == ([128 * MIB], [(0, 0)])
    assert ram_fissata.scaffali([64 * MIB]) == ([64 * MIB], [(0, 0)])
    assert ram_fissata.scaffali([0]) == ([ram_fissata.ALLINEA], [(0, 0)])
    assert ram_fissata.scaffali([]) == ([], [])


def test_i_pesi_si_incastrano_senza_sovrapporsi_e_senza_sprecare():
    for misure in (DOPPIO, SINGOLO, [1, 2, 3, 300, 5000, 7 * MIB, 9 * MIB, 0, 255, 256, 257],
                   [3 * 2 ** 30], [2 ** 30 + 1, 5, 2 ** 29]):
        _controlla(misure)
    doppio = sum(_controlla(DOPPIO))
    assert doppio == 672 * MIB and doppio / sum(DOPPIO) < 1.04
    assert sum(_controlla(SINGOLO)) == 320 * MIB
    insieme = DOPPIO * 17 + SINGOLO * 8
    capienze = _controlla(insieme)
    assert max(capienze) == ram_fissata.MENSOLA_MASSIMA
    assert sum(capienze) / sum(insieme) < 1.02


def test_senza_sistemare_la_ram_fissata_costava_quasi_la_meta_in_piu():
    arrotondato = sum(ram_fissata.potenza_su(misura) for misura in DOPPIO * 17 + SINGOLO * 8)
    giusto = ram_fissata.costo(DOPPIO * 17 + SINGOLO * 8)
    assert arrotondato / giusto > 1.4


def test_le_potenze_di_due():
    assert [ram_fissata.potenza_su(n) for n in (1, 2, 3, 4, 5, 1023)] == [1, 2, 4, 4, 8, 1024]
    assert [ram_fissata.potenza_giu(n) for n in (1, 2, 3, 4, 5, 1023)] == [1, 2, 2, 4, 4, 512]
    assert [ram_fissata.allinea(n) for n in (0, 1, 256, 257)] == [256, 256, 256, 512]


class _T:

    def __init__(self, numeri: np.ndarray) -> None:
        self.numeri = numeri

    def numel(self) -> int:
        return int(self.numeri.size)

    def element_size(self) -> int:
        return int(self.numeri.itemsize)

    @property
    def dtype(self):
        return self.numeri.dtype

    @property
    def shape(self):
        return self.numeri.shape

    def numpy(self):
        return self.numeri

    def __getitem__(self, fetta):
        return _T(self.numeri[fetta])

    def view(self, come):
        if isinstance(come, tuple):
            return _T(self.numeri.reshape(come))
        return _T(self.numeri.view(come))

    def copy_(self, altro) -> None:
        self.numeri[...] = altro.numeri

    def data_ptr(self) -> int:
        return self.numeri.__array_interface__["data"][0]

    def to(self, dispositivo, non_blocking=False):
        return self if dispositivo == "cpu" else _T(self.numeri.copy())

    def clone(self):
        return _T(self.numeri.copy())


@pytest.fixture
def torcia(monkeypatch):
    fissati: list = []

    def empty(quanti, dtype=None, pin_memory=False):
        fissati.append((quanti, pin_memory))
        return _T(np.zeros(quanti, dtype=np.uint8))

    finta = SimpleNamespace(empty=empty, uint8=np.uint8, fissati=fissati)
    monkeypatch.setitem(sys.modules, "torch", finta)
    return finta


def test_i_pesi_fissati_sono_copie_esatte_e_separate(torcia):
    dati = [_T(np.arange(n, dtype=np.float32).reshape(-1, 1) + n) for n in (300, 5, 1000, 1)]
    copie = ram_fissata.fissa(dati)
    assert [fissato for _quanti, fissato in torcia.fissati] == [True] * len(torcia.fissati)
    assert sum(quanti for quanti, _fissato in torcia.fissati) == ram_fissata.costo(
        [ram_fissata.byte_di(dato) for dato in dati])
    for dato, copia in zip(dati, copie, strict=True):
        assert np.array_equal(dato.numeri, copia.numeri) and copia.shape == dato.shape
    copie[2].numeri[...] = -1
    assert all(np.array_equal(dato.numeri, copia.numeri)
               for numero, (dato, copia) in enumerate(zip(dati, copie, strict=True))
               if numero != 2)


def test_se_la_ram_non_si_fissa_lo_dice(monkeypatch):
    def empty(*_dati, **_opzioni):
        raise RuntimeError("niente")

    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(empty=empty, uint8=np.uint8))
    assert ram_fissata.fissa([_T(np.zeros(4, dtype=np.float32))]) is None


def _pesi(cartella, tensori: dict) -> tuple:
    testa, corpo, da = {"__metadata__": {"formato": "pt"}}, b"", 0
    for nome, numeri in tensori.items():
        dati = numeri.tobytes()
        testa[nome] = {"dtype": "F32", "shape": list(numeri.shape),
                       "data_offsets": [da, da + len(dati)]}
        corpo += dati
        da += len(dati)
    scritta = json.dumps(testa).encode()
    percorso = cartella / "pesi.safetensors"
    percorso.write_bytes(struct.pack("<Q", len(scritta)) + scritta + corpo)
    return percorso, 8 + len(scritta)


def test_la_testa_dei_pesi_dice_dove_sta_ogni_peso(tmp_path):
    a = np.arange(6, dtype=np.float32).reshape(2, 3)
    b = np.full(5, 7, dtype=np.float32)
    percorso, inizio = _pesi(tmp_path, {"a": a, "b": b})
    assert precarico.indice_dei_pesi(percorso) == {"a": (inizio, 24, "F32"),
                                                   "b": (inizio + 24, 20, "F32")}
    grossa = tmp_path / "grossa.safetensors"
    grossa.write_bytes(struct.pack("<Q", precarico.TESTA_MASSIMA + 1))
    with pytest.raises(ValueError):
        precarico.indice_dei_pesi(grossa)


def test_il_lettore_porta_ogni_peso_preciso_dal_file(tmp_path, torcia):
    a = np.arange(6, dtype=np.float32).reshape(2, 3)
    b = np.full(5, 7, dtype=np.float32)
    percorso, _inizio = _pesi(tmp_path, {"a": a, "b": b})
    indice = precarico.indice_dei_pesi(percorso)
    lettore = precarico.Lettore(percorso)
    parti = []
    for nome, numeri in (("a", a), ("b", b)):
        parte = SimpleNamespace(_nel_file=indice[nome][:2], _lettore=lettore,
                                _in_ram=_T(np.zeros(numeri.shape, dtype=np.float32)))
        parti.append(parte)
    in_ram = SimpleNamespace(_in_ram=_T(np.ones(3, dtype=np.float32)))
    portati = precarico.porta_tutte([parti[1], in_ram, parti[0]], "cpu")
    assert np.array_equal(portati[0].numeri, b) and np.array_equal(portati[2].numeri, a)
    assert portati[1] is in_ram._in_ram
    assert torcia.fissati == [(2 * precarico.ALLINEA, False)]
    scheda = precarico.porta_tutte(parti, "scheda")
    assert np.array_equal(scheda[0].numeri, a) and np.array_equal(scheda[1].numeri, b)
    assert np.array_equal(portati[0].numeri, b) and np.array_equal(portati[2].numeri, a)
    vista = _T(np.zeros(20, dtype=np.uint8))
    lettore.leggi_in(parti[1], vista)
    assert np.array_equal(vista.numeri.view(np.float32), b)
    lettore.chiudi()
    assert lettore._file is None
    corto = SimpleNamespace(_nel_file=(indice["b"][0], 40), _lettore=lettore,
                            _in_ram=_T(np.zeros(10, dtype=np.float32)))
    with pytest.raises(EOFError):
        precarico.porta_tutte([corto], "cpu")
    lettore.chiudi()


def test_l_appoggio_del_precarico_costa_la_potenza_di_due_sopra():
    assert precarico.costo_appoggio(648 * MIB) == 2 ** 30
    assert precarico.costo_appoggio(2 ** 30) == 2 ** 30
    assert precarico.costo_appoggio(1) == precarico.ALLINEA
    assert precarico.serve_per([1, 256, 257]) == 4 * precarico.ALLINEA
