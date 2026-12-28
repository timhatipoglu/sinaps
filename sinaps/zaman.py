"""Zamana göre bakış: son günlerde ne oldu, bir kaydın öncesinde ve sonrasında ne vardı, haftalık gözden geçirme.

Yalnız okur. Neyin düzeltileceğine asistan kullanıcıyla birlikte karar verir.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from . import denetim, kayit
from .depo import Depo
from .dil import kisalt, tek_satir
from .indeks import KAYIT_TURLERI, Indeks
from .oturum import TASLAK

SINIR = 7000  # karakter; gözden geçirme bağlamı doldurmasın
HAFTA = 7
HATIRLATMA_ESIGI = 30  # bundan az kaydı olan kasada gözden geçirilecek bir şey yoktur
_ISARET = "gozden-gecirme"


def son_gunler(depo: Depo, gun: int = HAFTA, proje: str | None = None, n: int = 5) -> str:
    """Son `gun` günün oturum, karar ve dersleri; projeye göre, en hareketli proje önce."""
    ilk = _ilk_gun(depo, gun)
    with Indeks(depo) as ind:
        yeni = [k for k in ind.hepsi() if _gunu(k) >= ilk and k["tur"] in (*KAYIT_TURLERI, "oturum") and (not proje or k["proje"] == proje)]
    yeni.sort(key=_sirasi, reverse=True)
    if not yeni:
        return f"{ilk} tarihinden beri kayıt yok."
    satirlar = [f"# {ilk} – {_bugun(depo)}"]
    for ad, liste in _projelere(yeni):
        turler = {t: [k for k in liste if k["tur"] == t] for t in ("oturum", *KAYIT_TURLERI)}
        bos = sum(map(_taslak_mi, turler["oturum"]))
        satirlar.append(f"\n## {ad}: {len(turler['oturum'])} oturum" + (f" ({bos} kayıtsız kapanmış)" if bos else "") + f", {len(turler['karar'])} karar, {len(turler['ders'])} ders")
        turler["oturum"] = [k for k in turler["oturum"] if not _taslak_mi(k)]
        for tur, kayitlar in turler.items():
            satirlar += [_satir(k, kisalt(k["ozet"], 200) if tur == "oturum" else "") for k in kayitlar[:n]]
            if len(kayitlar) > n:
                satirlar.append(f"- … {len(kayitlar) - n} {tur} daha")
    return _sigdir(satirlar, SINIR)


def cevresi(depo: Depo, kimlik: str, n: int = 4, proje: str | None = None) -> str:
    """Kaydın hemen öncesinde ve sonrasında, aynı projede yazılanlar. `proje` verilirse başka projenin kaydı gösterilmez."""
    with Indeks(depo) as ind:
        k = ind.bul(kimlik)
        if not k:
            raise ValueError(f"Böyle bir kayıt yok: {kisalt(kimlik, 90)}. Kimliği `ara` sonucundan al.")
        if proje and k["proje"] and k["proje"] != proje:
            raise ValueError(f"Bu kayıt {proje} projesinde değil, {k['proje']} projesinde. Yine de istiyorsan `cwd` vermeden çağır.")
        sira = sorted((x for x in ind.hepsi(proje=k["proje"]) if x["tur"] in (*KAYIT_TURLERI, "oturum") or x["no"] == k["no"]), key=_sirasi)
    yer = next(i for i, x in enumerate(sira) if x["no"] == k["no"])
    satirlar = ["Önce:", *map(_satir, sira[max(yer - n, 0) : yer]), "Bu kayıt:", _satir(k), "Sonra:", *map(_satir, sira[yer + 1 : yer + 1 + n])]
    return "\n".join(satirlar)


def gozden_gecir(depo: Depo, gun: int = HAFTA, n: int = 3) -> str:
    """Haftanın özeti, yarım kalanlar ve hafızanın bakım listesi; tek metin."""
    ilk = _ilk_gun(depo, gun)
    with Indeks(depo) as ind:
        hepsi = ind.hepsi()
    yeni = sorted((k for k in hepsi if _gunu(k) >= ilk), key=_sirasi, reverse=True)
    oturumlar = [k for k in hepsi if k["tur"] == "oturum"]
    p = ["## Ne oldu"]
    for ad, liste in _projelere([k for k in yeni if k["tur"] in (*KAYIT_TURLERI, "oturum")]):
        say = {t: sum(k["tur"] == t for k in liste) for t in ("oturum", *KAYIT_TURLERI)}
        p.append(f"\n**{ad}:** {say['oturum']} oturum, {say['karar']} karar, {say['ders']} ders")
        p += [f"- [{_tur(k)}] {kisalt(k['baslik'], 130)}" for t in KAYIT_TURLERI for k in [k for k in liste if k["tur"] == t][:n]]
    if len(p) == 1:
        p.append("Kayıt yok.")
    bolumler = [p]

    p = ["## Yarım kalan"]
    bolumler.append(p)
    bekleyen = []
    for k in hepsi:
        if k["tur"] == "proje" and k["yol"] == kayit.durum_yolu(depo, k["proje"] or ""):
            sirada = [s for s in depo.oku(k["yol"]).bolum("Sırada").split("\n") if s.strip(" —")]
            son = max((_gunu(o) for o in oturumlar if o["proje"] == k["proje"]), default=k["guncel"])
            if sirada:
                bekleyen.append((son, k["proje"], sirada))
    for son, ad, sirada in sorted(bekleyen):
        gun_ = _tarih(son)  # elle açılmış belgede tarih eksik ya da bozuk olabilir
        durgun = f" · {(depo.simdi().date() - gun_).days} gündür çalışılmadı" if gun_ and son < ilk else ""
        p.append(f"**{ad}**{durgun}: {len(sirada)} iş sırada")
        p += [kisalt(s, 130) for s in sirada[:n]] + ([f"- … {len(sirada) - n} iş daha"] if len(sirada) > n else [])
    bos = [k for k in yeni if k["tur"] == "oturum" and _taslak_mi(k)]
    if bos:
        p.append(f"**Kayıt yazılmadan kapanan oturum:** {len(bos)}. İçinde unutulan karar ya da ders varsa şimdi yaz.")
        p += [_satir(k, kisalt(k["ozet"].split("Değişenler:")[-1].split("Değişen dosyalar:")[-1].strip(), 120)) for k in bos[:n]]

    d = denetim.denetle(depo, en_cok=n)
    p = [f"## Hafızanın bakımı ({d['bulgu_sayisi']} bulgu)"]
    bolumler.append(p)
    for ad, b in d.items():
        if isinstance(b, dict):
            p.append(f"**{ad.replace('_', ' ')} ({b['sayi']}):** {b['yapilacak']}")
            p += [_bulgu(o) for o in b["ornek"]]
    depo.yerel(_ISARET).write_text(_bugun(depo), encoding="utf-8")
    son = (
        "## Şimdi\n\nBunu kullanıcıya kısa ve sade anlat: hafta nasıl geçti, ne yarım kaldı, hangi kayıtlar düzeltilmeli. Düzeltmeleri liste hâlinde "
        "öner; bitmiş işi `kapat` çağrısında `biten` ile listeden düşür; kayıtların dosyasını okumadan ve kullanıcı onaylamadan `bagla`, `gecersiz` ya da `denetle` (`dogrulanan`) çağırma."
    )
    # Her bölümün kendi payı var: çok kayıtlı bir hafta, yarım kalanları ve bakımı dışarıda bırakmasın.
    kalan, metinler = SINIR - len(son), []
    for i, b in enumerate(bolumler):
        metinler.append(_sigdir(b, kalan // (len(bolumler) - i)))
        kalan -= len(metinler[-1])
    return "\n\n".join([f"# Gözden geçirme: {ilk} – {_bugun(depo)}", *metinler, son])


def hatirlat(depo: Depo, kayit_sayisi: int) -> str:
    """Gözden geçirme bir haftayı aştıysa açılış paketine tek satır; günde en çok bir kez."""
    if kayit_sayisi < HATIRLATMA_ESIGI:
        return ""
    isaret, hatirlatma = depo.yerel(_ISARET), depo.yerel(_ISARET + "-hatirlatma")
    son = isaret.read_text(encoding="utf-8").strip() if isaret.exists() else ""
    if not _tarih(son):
        son = ""
    if son > _ilk_gun(depo, HAFTA + 1) or (hatirlatma.exists() and hatirlatma.read_text(encoding="utf-8").strip() == _bugun(depo)):
        return ""
    hatirlatma.write_text(_bugun(depo), encoding="utf-8")
    return ("Son gözden geçirme: " + son if son else "Hafıza hiç gözden geçirilmedi") + ". İş bitince kullanıcıya öner; isterse `gozden_gecir` çağır."


def _bugun(depo: Depo) -> str:
    return depo.simdi().strftime("%Y-%m-%d")


def _ilk_gun(depo: Depo, gun: int) -> str:
    return (depo.simdi() - timedelta(days=max(gun, 1) - 1)).strftime("%Y-%m-%d")


def _tarih(gun: str) -> date | None:
    try:
        return date.fromisoformat(gun)
    except ValueError:
        return None


def _gunu(k: dict) -> str:
    """Oturumda son çalışılan gün: uzun iş, bittiği haftada da görünür. Ötekilerde yazıldığı gün."""
    return k["guncel"] if k["tur"] == "oturum" else k["tarih"]


def _sirasi(k: dict) -> tuple[str, str, str]:
    """Oturum kapandığı, öteki kayıt yazıldığı anda yer alır."""
    return _gunu(k), k["an"], k["kimlik"]


def _tur(k: dict) -> str:
    return k["tur"] + (", geçersiz" if k["durum"] == "gecersiz" else "")


def _projelere(kayitlar: list[dict]) -> list[tuple[str, list[dict]]]:
    gruplar = defaultdict(list)
    for k in kayitlar:
        gruplar[k["proje"] or "genel"].append(k)
    return sorted(gruplar.items(), key=lambda g: -len(g[1]))


def _taslak_mi(k: dict) -> bool:
    return k["ozet"].startswith(TASLAK)


def _satir(k: dict, ek: str = "") -> str:
    return f"- [{_tur(k)}] {_gunu(k)} {kisalt(tek_satir(ek or k['baslik']), 200)} · {k['kimlik']}"


def _bulgu(o: dict) -> str:
    parcalar = []
    for ad, d in o.items():
        if isinstance(d, dict):
            parcalar.append(f"{kisalt(d['baslik'], 90)} ({d['kimlik']})")
        elif d and ad != "ortak":
            parcalar.append(", ".join(d) if isinstance(d, list) else str(d))
    return "- " + (" ↔ ".join(parcalar) if parcalar else str(o))


def _sigdir(satirlar: list[str], sinir: int) -> str:
    """Satırı ortadan bölmez; sığmayanı söyler."""
    cikan, boy = [], 0
    for i, s in enumerate(satirlar):
        boy += len(s) + 1
        if boy > sinir:
            return "\n".join([*cikan, f"… {len(satirlar) - i} satır sığmadı; `gun`, `n` ya da `cwd` ile daralt."])
        cikan.append(s)
    return "\n".join(cikan)
