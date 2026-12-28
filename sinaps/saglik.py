"""Hafızanın işe yarayıp yaramadığını sayıyla söyler."""

from __future__ import annotations

import contextlib
import json
import time
from collections import Counter
from datetime import timedelta

from .denetim import ESKI_GUN, eskimisler
from .depo import Depo, degistir
from .dil import kisalt, tek_satir
from .indeks import KAYIT_TURLERI, Indeks
from .oturum import TASLAK
from .surum import adressiz

GUNLUK, GUNLUK_SATIR = "hatalar.log", 50
YEDEK_GUN = 7


def hata_yaz(depo: Depo, nerede: str, hata: object) -> None:
    """Arka plandaki hata kimseye görünmez; `saglik` göstersin diye bu makinede tutulur."""
    with contextlib.suppress(Exception):  # günlük yazılamıyorsa asıl iş yine sürer
        yol = depo.yerel(GUNLUK)
        eski = yol.read_text(encoding="utf-8").splitlines() if yol.exists() else []
        satir = f"{depo.simdi():%Y-%m-%d %H:%M} {nerede}: {kisalt(adressiz(tek_satir(str(hata))) or type(hata).__name__, 240)}"
        degistir(yol, "\n".join([*eski, satir][-GUNLUK_SATIR:]) + "\n", 0o600)


def son_hatalar(depo: Depo, gun: int = 7) -> list[str]:
    yol = depo.yerel(GUNLUK)
    sinir = f"{depo.simdi() - timedelta(days=gun):%Y-%m-%d}"
    return [s for s in yol.read_text(encoding="utf-8").splitlines() if s[:10] >= sinir] if yol.exists() else []


def yedek_uyarisi(depo: Depo) -> str:
    if depo.repo.sor("remote", "get-url", "origin"):
        return ""
    try:
        gecen = (time.time() - float(depo.yerel("yedek").read_text(encoding="utf-8"))) / 86400
    except (OSError, ValueError):
        return "Kasanın kopyası yok, yalnız bu bilgisayarda duruyor. `yedekle --yer <dış disk>` ya da `kur --uzak <özel depo>`."
    return f"Son yedek {int(gecen)} gün önce alındı; `yedekle` ile yenile." if gecen > YEDEK_GUN else ""


def olc(depo: Depo, baglantilar: list[str] | None = None) -> dict:
    """`baglantilar`: kurulumda bulunan sorunlar (bkz. kurulum.sorunlar)."""
    with Indeks(depo) as ind:
        hepsi = ind.hepsi()
        gecerli = [k for k in hepsi if k["tur"] in KAYIT_TURLERI and k["durum"] != "gecersiz"]
        zor = [k["kimlik"] for k in gecerli if k["kimlik"] not in {s["kimlik"] for s in ind.ara(" ".join(json.loads(k["anahtar"])), 3, turler=KAYIT_TURLERI)}]
        bagsiz = sum(1 for k in gecerli if not ind.komsular(k))
        nedenli = ind.vt.execute("SELECT count(*) FROM bag WHERE tur<>'gecer'").fetchone()[0]
    gunluk = sorted((k for k in hepsi if k["tur"] == "oturum"), key=lambda k: k["kimlik"], reverse=True)[:30]
    taslak = sum(1 for k in gunluk if k["ozet"].startswith(TASLAK))
    eski = [k["kimlik"] for k in eskimisler(depo, gecerli)]

    uyarilar, hatalar = list(baglantilar or []), son_hatalar(depo)
    if hatalar:
        uyarilar.append(f"Son 7 günde arka planda {len(hatalar)} hata oldu; en yenisi: {hatalar[-1]}")
    if yedek := yedek_uyarisi(depo):
        uyarilar.append(yedek)
    if taslak * 3 > len(gunluk):
        uyarilar.append(f"Son {len(gunluk)} oturumun {taslak} tanesi kayıt yazılmadan kapanmış.")
    if len(zor) * 20 > len(gecerli):
        uyarilar.append(f"{len(zor)} kayıt kendi anahtar sözcükleriyle bile zor bulunuyor.")
    if eski:
        uyarilar.append(f"{len(eski)} karar {ESKI_GUN} günden eski; hâlâ geçerliler mi? `denetle` gösterir.")
    return {
        "kasa": str(depo.kok),
        "sayilar": {**Counter(k["tur"] for k in hepsi), "gecersiz": sum(k["durum"] == "gecersiz" for k in hepsi)},
        "bulunabilirlik": {"olculen": len(gecerli), "ilk_ucte": len(gecerli) - len(zor), "zor": zor[:20]},
        "baglar": {"nedenli": nedenli, "bagsiz_kayit": bagsiz},
        "oturumlar": {"son": len(gunluk), "taslak": taslak},
        "gozden_gecir": eski[:20],
        "uyarilar": uyarilar,
    }
