import io
import urllib.error

import pytest

from officina.miglioria import da_hf, lucidflux_pesi


class Risposta:

    def __init__(self, corpo: bytes, stato: int = 200, rompi_dopo: int | None = None,
                 lunghezza: int | None = None):
        self._dentro = io.BytesIO(corpo)
        self.status = stato
        self.headers = {"Content-Length": str(len(corpo) if lunghezza is None else lunghezza)}
        self._rompi_dopo = rompi_dopo

    def read(self, quanti):
        if self._rompi_dopo is not None and self._dentro.tell() >= self._rompi_dopo:
            raise ConnectionResetError("rete caduta")
        if self._rompi_dopo is not None:
            quanti = min(quanti, self._rompi_dopo - self._dentro.tell())
        return self._dentro.read(quanti)

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _server(tutto: bytes, risposte=None):
    chieste = []

    def apri(richiesta, timeout=None):
        chieste.append(richiesta)
        if risposte:
            prossima = risposte.pop(0)
            if isinstance(prossima, Exception):
                raise prossima
            return prossima
        intervallo = richiesta.get_header("Range")
        if intervallo:
            da = int(intervallo.split("=")[1].rstrip("-"))
            return Risposta(tutto[da:], 206)
        return Risposta(tutto)

    return apri, chieste


def test_riprende_da_dove_era_arrivato(tmp_path):
    (tmp_path / "pesi.bin.parte").write_bytes(b"abc")
    apri, chieste = _server(b"abcdef")
    arrivo = da_hf.prendi("ente/modello", "pesi.bin", "giro1", tmp_path, None, apri=apri)
    assert arrivo.read_bytes() == b"abcdef"
    assert not (tmp_path / "pesi.bin.parte").exists()
    assert chieste[0].get_header("Range") == "bytes=3-"


def test_se_il_server_ricomincia_da_capo_non_si_attacca_in_fondo(tmp_path):
    (tmp_path / "pesi.bin.parte").write_bytes(b"abc")
    apri, _ = _server(b"abcdef", [Risposta(b"abcdef", 200)])
    arrivo = da_hf.prendi("ente/modello", "pesi.bin", None, tmp_path, None, apri=apri)
    assert arrivo.read_bytes() == b"abcdef"


def test_se_la_rete_cade_a_meta_riprende_senza_ripartire_da_zero(tmp_path):
    tutto = b"x" * 10 + b"y" * 10
    apri, chieste = _server(tutto, [Risposta(tutto, 200, rompi_dopo=10)])
    arrivo = da_hf.prendi("ente/modello", "pesi.bin", None, tmp_path, None, apri=apri,
                          aspetta=lambda _s: None)
    assert arrivo.read_bytes() == tutto
    assert chieste[1].get_header("Range") == "bytes=10-"


def test_se_arriva_meno_del_dichiarato_non_lo_da_per_finito(tmp_path):
    tutto = b"abcdef"
    apri, chieste = _server(tutto, [Risposta(b"abc", 200, lunghezza=6)])
    arrivo = da_hf.prendi("ente/modello", "pesi.bin", None, tmp_path, None, apri=apri,
                          aspetta=lambda _s: None)
    assert arrivo.read_bytes() == tutto
    assert chieste[1].get_header("Range") == "bytes=3-"


def test_dopo_troppi_tentativi_si_arrende_e_tiene_il_pezzo(tmp_path):
    rotte = [Risposta(b"abcdef", 200, rompi_dopo=2)] + [
        urllib.error.URLError("niente rete") for _ in range(da_hf.TENTATIVI)]
    apri, _ = _server(b"abcdef", rotte)
    with pytest.raises(OSError):
        da_hf.prendi("ente/modello", "pesi.bin", None, tmp_path, None, apri=apri,
                     aspetta=lambda _s: None)
    assert (tmp_path / "pesi.bin.parte").read_bytes() == b"ab"
    assert not (tmp_path / "pesi.bin").exists()


def test_la_chiave_non_segue_il_rimando_e_il_rifiuto_si_riconosce(tmp_path):
    rifiuto = urllib.error.HTTPError("u", 403, "no", {}, None)
    apri, chieste = _server(b"", [rifiuto])
    with pytest.raises(da_hf.RispostaRifiutata) as preso:
        da_hf.prendi("ente/chiuso", "pesi.bin", None, tmp_path, "segreta", apri=apri)
    assert lucidflux_pesi.e_il_cancello(preso.value)
    assert chieste[0].unredirected_hdrs["Authorization"] == "Bearer segreta"
    assert "Authorization" not in chieste[0].headers


def test_i_resti_dei_vecchi_scaricamenti_si_tolgono(tmp_path):
    resti = tmp_path / ".cache" / "huggingface" / "download"
    resti.mkdir(parents=True)
    (resti / "pesi.bin.1a2b3c4d.incomplete").write_bytes(b"z" * 100)
    apri, _ = _server(b"abc")
    da_hf.prendi("ente/modello", "pesi.bin", None, tmp_path, None, apri=apri)
    assert list(resti.rglob("*.incomplete")) == []


def test_l_indirizzo_e_quello_di_hugging_face(monkeypatch):
    monkeypatch.delenv("HF_ENDPOINT", raising=False)
    assert da_hf.indirizzo("ente/m", "a b/c.bin", "v1") == \
        "https://huggingface.co/ente/m/resolve/v1/a%20b/c.bin"
    assert da_hf.indirizzo("ente/d", "f.zip", None, "dataset") == \
        "https://huggingface.co/datasets/ente/d/resolve/main/f.zip"


def test_se_c_e_gia_non_scarica(tmp_path):
    (tmp_path / "pesi.bin").write_bytes(b"pronto")
    apri, chieste = _server(b"altro")
    assert da_hf.prendi("ente/m", "pesi.bin", None, tmp_path, None,
                        apri=apri).read_bytes() == b"pronto"
    assert chieste == []
