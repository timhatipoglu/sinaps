"""Kasanın tek dosyalık yedeği: bütün geçmişiyle bir git paketi (bundle).

Uzak depo kullanmayanlar içindir. Geri yüklemek için Sinaps gerekmez: `git clone <paket> beyin` yeter.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from .depo import Depo, DepoHatasi, degistir

SAKLANAN = 5


def yedekle(depo: Depo, yer: str) -> dict:
    """Paketi yazar, doğrular ve yer değiştirir; en yeni beş yedek kalır. Commit'lenmemiş notlar pakete girmez, sayısı bildirilir."""
    hedef = Path(yer).expanduser().resolve()
    if not hedef.is_dir():
        raise DepoHatasi(f"Yedek klasörü yok: {hedef}. Dış disk takılı mı?")
    if hedef.is_relative_to(depo.kok):
        raise DepoHatasi("Yedek kasanın içine yazılamaz; başka bir disk seç.")
    r = depo.repo
    if not r.bas():
        raise DepoHatasi("Kasada henüz kayıt yok.")
    ad = f"{depo.kok.name}-{depo.simdi():%Y%m%d-%H%M%S}.bundle"
    ara = hedef / f".{ad}.{os.getpid()}"
    try:
        r.yap("bundle", "create", "--quiet", str(ara), "--all", sure=600)
        r.yap("bundle", "verify", "--quiet", str(ara), sure=600)
        os.replace(ara, hedef / ad)
    finally:
        ara.unlink(missing_ok=True)
    eskiler = sorted(hedef.glob(f"{depo.kok.name}-{'[0-9]' * 8}-{'[0-9]' * 6}.bundle"))[:-SAKLANAN]
    for e in eskiler:
        e.unlink()
    degistir(depo.yerel("yedek"), str(time.time()), 0o600)
    disarida = [k[3:] for k in r.sor("status", "--porcelain", "--untracked-files=all", "--no-renames", "-z").split("\0") if k and not depo.gizli(k[3:])]
    sonuc = {"yedek": str(hedef / ad), "bayt": (hedef / ad).stat().st_size, "geri_yukleme": f'git clone "{hedef / ad}" beyin'}
    if disarida:
        sonuc["kaydedilmemis"] = len(disarida)
        sonuc["not"] = "Elle değiştirdiğin bu dosyalar henüz git'e kaydedilmediği için yedekte yok; `yedekle --hepsi` onları da kaydeder."
    return sonuc
