"""Hafızanın işe yarayıp yaramadığını sayıyla söyler."""

from __future__ import annotations

import json
from collections import Counter
from datetime import timedelta

from .depo import Depo
from .indeks import KAYIT_TURLERI, Indeks
from .oturum import TASLAK

ESKI_GUN = 120


def olc(depo: Depo) -> dict:
    with Indeks(depo) as ind:
        hepsi = ind.hepsi()
        gecerli = [k for k in hepsi if k["tur"] in KAYIT_TURLERI and k["durum"] != "gecersiz"]
        zor = [k["kimlik"] for k in gecerli if k["kimlik"] not in {s["kimlik"] for s in ind.ara(" ".join(json.loads(k["anahtar"])), 3, turler=KAYIT_TURLERI)}]
        bagsiz = sum(1 for k in gecerli if not ind.komsular(k))
        nedenli = ind.vt.execute("SELECT count(*) FROM bag WHERE tur<>'gecer'").fetchone()[0]
    gunluk = sorted((k for k in hepsi if k["tur"] == "oturum"), key=lambda k: k["kimlik"], reverse=True)[:30]
    taslak = sum(1 for k in gunluk if k["ozet"].startswith(TASLAK))
    sinir = (depo.simdi() - timedelta(days=ESKI_GUN)).strftime("%Y-%m-%d")
    eski = [k["kimlik"] for k in gecerli if k["tur"] == "karar" and "" < k["tarih"] < sinir]

    uyarilar = []
    if taslak * 3 > len(gunluk):
        uyarilar.append(f"Son {len(gunluk)} oturumun {taslak} tanesi kayıt yazılmadan kapanmış.")
    if len(zor) * 20 > len(gecerli):
        uyarilar.append(f"{len(zor)} kayıt kendi anahtar sözcükleriyle bile zor bulunuyor.")
    if eski:
        uyarilar.append(f"{len(eski)} karar {ESKI_GUN} günden eski; hâlâ geçerliler mi?")
    return {
        "kasa": str(depo.kok),
        "sayilar": {**Counter(k["tur"] for k in hepsi), "gecersiz": sum(k["durum"] == "gecersiz" for k in hepsi)},
        "bulunabilirlik": {"olculen": len(gecerli), "ilk_ucte": len(gecerli) - len(zor), "zor": zor[:20]},
        "baglar": {"nedenli": nedenli, "bagsiz_kayit": bagsiz},
        "oturumlar": {"son": len(gunluk), "taslak": taslak},
        "gozden_gecir": eski[:20],
        "uyarilar": uyarilar,
    }
