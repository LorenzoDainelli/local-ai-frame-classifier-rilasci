import json

from officina.programma import partenza


def test_ogni_misura_dice_quanto_abbiamo_letto_noi_e_quanto_il_disco_intero(tmp_path, monkeypatch):
    monkeypatch.setattr(partenza.carta, "casa", lambda: tmp_path)
    ore = iter([0.0, 15.0, 30.0])
    nostri = iter([(0, 0), (300 * partenza.MEGA, 20 * partenza.MEGA),
                   (310 * partenza.MEGA, 20 * partenza.MEGA)])
    tutti = iter([(0, 0), (2000 * partenza.MEGA, 50 * partenza.MEGA), None])
    misura = partenza.Partenza("0.5.290", nostri=lambda: next(nostri), tutti=lambda: next(tutti),
                               fili=lambda: ["preparazione", "ritocchi"],
                               orologio=lambda: next(ore))
    misura.misura()
    misura.misura()
    scritto = json.loads(partenza.file_dell_avvio().read_text(encoding="utf-8"))
    assert scritto["righe"] == [[15, 300, 20, 2000, 50, ["preparazione", "ritocchi"]],
                                [30, 10, 0, None, None, ["preparazione", "ritocchi"]]]
    testo = partenza.resoconto()
    assert testo.startswith("Ultimo avvio · 0.5.290 · ")
    assert "15 · 300 · 20 · 2000 · 50 · preparazione, ritocchi" in testo
    assert "30 · 10 · 0 · ? · ? · preparazione, ritocchi" in testo


def test_senza_misure_lo_dice(tmp_path, monkeypatch):
    monkeypatch.setattr(partenza.carta, "casa", lambda: tmp_path)
    assert partenza.resoconto() == "Ultimo avvio: non ancora misurato su questo computer."


def test_si_ferma_dopo_dieci_minuti(tmp_path, monkeypatch):
    monkeypatch.setattr(partenza.carta, "casa", lambda: tmp_path)
    tempo = [0.0]

    def orologio():
        tempo[0] += 100.0
        return tempo[0]

    misura = partenza.Partenza("x", nostri=lambda: (0, 0), tutti=lambda: (0, 0),
                               fili=list, orologio=orologio)
    misura.gira(ogni=0.0, per_quanto=partenza.PER_QUANTO)
    assert 1 <= len(misura.righe) <= partenza.PER_QUANTO / 100


def test_i_fili_sono_solo_i_nostri_nomi_in_codice():
    import threading

    pronto = threading.Event()
    fili = [threading.Thread(target=pronto.wait, name=nome, daemon=True)
            for nome in ("preparazione", "Thread-7", "asyncio_0")]
    for filo in fili:
        filo.start()
    try:
        visti = partenza._fili()
    finally:
        pronto.set()
    assert "preparazione" in visti and "Thread-7" not in visti and "asyncio_0" not in visti


def test_i_byte_nostri_si_leggono_davvero():
    letti = partenza._byte_nostri()
    assert letti is None or (letti[0] >= 0 and letti[1] >= 0)
