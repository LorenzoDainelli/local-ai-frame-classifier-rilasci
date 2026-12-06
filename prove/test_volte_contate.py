from __future__ import annotations

import math
import random

import pytest

from officina.parole import volte


def _film(durata_s=6.0, al_secondo=30, alta=0.5, piedi=0.9, salti=(), altezza=0.15, aria_s=0.3,
          piegate=(), rumore=0.0, scossa=0.0, scossa_hz=2.0, buchi=(), crescita=0.0, griglia=0,
          seme=1, fondo=None):
    caso = random.Random(seme)
    passo = 1000 / al_secondo
    fuori = []
    n = int(durata_s * al_secondo)
    for i in range(n):
        t = round(i * passo)
        if any(da <= t < a for da, a in buchi):
            continue
        h = alta * (1 + crescita * t / (durata_s * 1000))
        b = piedi + crescita * 0.2 * t / (durata_s * 1000)
        su = 0.0
        for centro in salti:
            u = (t / 1000 - centro) / (aria_s / 2)
            if abs(u) < 1:
                su = max(su, altezza * h * (1 - u * u))
        giu = 0.0
        for centro in piegate:
            u = (t / 1000 - centro) / 0.35
            if abs(u) < 1:
                giu = max(giu, 0.25 * h * math.cos(u * math.pi / 2))
        y = b - h + giu - su
        hh = h - giu
        mossa = scossa * h * math.sin(2 * math.pi * scossa_hz * t / 1000)
        y += mossa + caso.gauss(0, rumore * h)
        fine = y + hh + caso.gauss(0, rumore * h)
        if fondo is not None:
            fine = min(fine, fondo)
        if griglia:
            y = round(y * griglia) / griglia
            fine = round(fine * griglia) / griglia
        fuori.append((t, 0.4, y, 0.2, fine - y))
    return fuori


def _vicino(istanti, attesi, entro_ms=60):
    return len(istanti) == len(attesi) and all(abs(t - a * 1000) <= entro_ms for t, a in zip(istanti, attesi))


def test_salti_puliti():
    fatto = volte.conta(_film(salti=(1, 2, 3, 4, 5)))
    assert fatto.volte == 5
    assert _vicino(fatto.istanti_ms, (1, 2, 3, 4, 5))
    assert fatto.sicuro


@pytest.mark.parametrize("seme", range(10))
def test_salti_bassi_col_rumore(seme):
    fatto = volte.conta(_film(salti=(1.2, 2.6, 4.1), altezza=0.08, rumore=0.006, seme=seme))
    assert fatto.volte == 3


def test_corda_veloce_a_60_al_secondo():
    centri = tuple(1 + 0.4 * i for i in range(7))
    fatto = volte.conta(_film(al_secondo=60, salti=centri, altezza=0.06, aria_s=0.22, rumore=0.004))
    assert fatto.volte == 7
    assert _vicino(fatto.istanti_ms, centri, 40)


def test_piegarsi_non_e_saltare():
    fatto = volte.conta(_film(piegate=(1, 2, 3, 4), rumore=0.004))
    assert fatto.volte == 0


def test_si_piega_e_poi_salta():
    fatto = volte.conta(_film(piegate=(0.8, 2.8), salti=(1.3, 3.3), rumore=0.004))
    assert fatto.volte == 2
    assert _vicino(fatto.istanti_ms, (1.3, 3.3))


@pytest.mark.parametrize("seme", range(5))
def test_camera_che_trema(seme):
    fatto = volte.conta(_film(salti=(1.5, 3, 4.5), scossa=0.012, scossa_hz=2.5, rumore=0.004, seme=seme))
    assert fatto.volte == 3


def test_tremare_da_solo_non_conta_ma_mette_il_dubbio():
    fatto = volte.conta(_film(scossa=0.015, scossa_hz=1.5))
    assert fatto.volte == 0
    assert "quasi_salti" in fatto.dubbi
    assert not fatto.sicuro


def test_piccoli_buchi_si_saltano():
    fatto = volte.conta(_film(salti=(1, 2, 3, 4), buchi=((1500, 1650), (3400, 3550))))
    assert fatto.volte == 4
    assert "buchi" not in fatto.dubbi


def test_buco_lungo_mette_il_dubbio():
    fatto = volte.conta(_film(salti=(1, 4, 5), buchi=((2000, 3000),)))
    assert fatto.volte == 3
    assert "buchi" in fatto.dubbi


@pytest.mark.parametrize("seme", range(5))
def test_persona_piccola_lontana(seme):
    fatto = volte.conta(_film(alta=0.08, salti=(1, 2.2, 3.4, 4.6), altezza=0.2, rumore=0.01,
                              griglia=1008, seme=seme))
    assert fatto.volte == 4


def test_piedi_fuori_dal_quadro():
    fatto = volte.conta(_film(piedi=1.05, salti=(1, 2.5, 4), altezza=0.15, fondo=1.0))
    assert fatto.volte == 3
    assert "piedi_fuori" in fatto.dubbi
    assert not fatto.sicuro


def test_pochi_fotogrammi_al_secondo():
    fatto = volte.conta(_film(al_secondo=10, salti=(1, 2.5, 4), aria_s=0.45))
    assert fatto.volte == 3


def test_viene_verso_la_camera():
    fatto = volte.conta(_film(salti=(1.5, 3, 4.5), crescita=0.6, rumore=0.004))
    assert fatto.volte == 3


def test_comincia_in_aria():
    fatto = volte.conta(_film(salti=(0.0, 2, 4)))
    assert fatto.volte == 2


def test_troppo_corto_non_si_conta():
    assert volte.conta(_film(durata_s=0.2)) is None
    assert volte.conta([]) is None


def test_salti_vicini_non_si_contano_due_volte():
    fatto = volte.conta(_film(salti=(1, 1.15, 3), aria_s=0.15, altezza=0.15))
    assert fatto.volte == 2


def test_impara_quanto_e_alto_un_salto():
    esempi = [(_film(salti=(1, 2, 3), altezza=0.03, seme=s), 3) for s in range(3)]
    assert volte.conta(esempi[0][0]).volte < 3
    salto = volte.impara_il_salto(esempi)
    assert salto < volte.SALTO_MINIMO
    assert all(volte.conta(punti, salto).volte == 3 for punti, _ in esempi)


def test_senza_esempi_resta_il_salto_di_partenza():
    assert volte.impara_il_salto([]) == volte.SALTO_MINIMO


def test_piedi_coperti_per_un_momento_non_e_un_salto():
    punti = _film(salti=(1, 4.5), rumore=0.004)
    coperti = [(t, x, y, w, h - 0.2 * 0.5 if 2000 <= t < 3000 else h) for t, x, y, w, h in punti]
    fatto = volte.conta(coperti)
    assert fatto.volte == 2
    assert _vicino(fatto.istanti_ms, (1, 4.5))
    assert not fatto.sicuro


@pytest.mark.parametrize("seme", range(20))
def test_tutto_insieme_difficile(seme):
    caso = random.Random(seme)
    centri = sorted(caso.sample([1.0, 1.6, 2.2, 2.8, 3.4, 4.0, 4.6, 5.2], caso.randint(1, 6)))
    fatto = volte.conta(_film(salti=tuple(centri), altezza=caso.uniform(0.1, 0.2),
                              rumore=0.006, scossa=0.006, scossa_hz=caso.uniform(0.5, 3),
                              al_secondo=caso.choice((24, 30, 60)), seme=seme,
                              piegate=(5.8,), crescita=caso.uniform(-0.3, 0.3)))
    assert fatto.volte == len(centri)
