"""Kayıtların hâlâ doğru olup olmadığını sorgulatan denetim.

Kendisi hüküm vermez ve hiçbir kaydı değiştirmez: şüpheli olanı ve nedenini söyler, kararı asistan ya da kullanıcı verir.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from . import kayit
from .depo import Depo
from .dil import katla, kisalt, kok, sozcukler
from .indeks import KAYIT_TURLERI, Indeks

ESKI_GUN = 120
BENZER = 0.5  # başlık ve anahtar köklerinin ortak payı
_DOSYA = re.compile(r"`([\w.@-]+(?:/[\w.@-]+)+\.\w{1,8})`")
_OLUMSUZ = re.compile(r"\w{2,}(?:maz|mez|masin|mesin|mayacak|meyecek|madi|medi)\w{0,4}|degil|yok|yasak|asla|never|not|no")


def denetle(depo: Depo, cwd: str | None = None, proje: str | None = None, en_cok: int = 5) -> dict:
    """Bulgular türlerine göre; her türden en çok `en_cok` örnek ve toplam sayı."""
    with Indeks(depo) as ind:
        hepsi = {k["kimlik"]: k for k in ind.hepsi()}
        gecerli = [k for k in hepsi.values() if k["tur"] in KAYIT_TURLERI and k["durum"] != "gecersiz"]
        baglar = [(b["kimlik"], b["hedef"], b["tur"]) for b in ind.vt.execute("SELECT k.kimlik, b.hedef, b.tur FROM bag b JOIN kayit k ON k.no=b.no")]
    ilgili = [k for k in gecerli if not proje or k["proje"] in (proje, None)]
    icinde = {k["kimlik"] for k in ilgili}
    bagli = {frozenset(b[:2]) for b in baglar if b[0] in icinde}

    celisen, dayanaksiz, kopuk = [], [], []
    for kaynak, hedef, tur in baglar:
        if kaynak not in icinde:
            continue
        h = hepsi.get(hedef)
        if h is None:
            if re.match(r"\d{4}-\d\d-\d\d-", hedef):  # yalnız kayıt kimlikleri; elle yazılmış not bağları kullanıcının işi
                kopuk.append({"kayit": _ad(hepsi[kaynak]), "olmayan": hedef})
        elif tur == "celisir" and h["durum"] != "gecersiz":
            celisen.append({"kayit": _ad(hepsi[kaynak]), "celistigi": _ad(h)})
        elif tur in ("dayanir", "gelistirir") and h["durum"] == "gecersiz" and not _dayanagi_yenilendi(depo, hepsi[kaynak], h, bagli):
            dayanaksiz.append({"kayit": _ad(hepsi[kaynak]), "gecersiz_dayanak": _ad(h), "yerine": h["yerine"]})

    with Indeks(depo) as ind:
        baglanabilir = _baglanabilirler(ind, ilgili, bagli)
    bulgular = {
        "celisen": (celisen, "İkisi de geçerli görünüyor. Yanlış olanı `gecersiz` yap."),
        "dayanagi_gecersiz": (dayanaksiz, "Dayandığı kayıt eskimiş. Hâlâ doğruysa `dogrulanan` ile bildir ve yeni dayanağa `bagla`, değilse `gecersiz` yap."),
        "benzer": (_benzerler(depo, ilgili, bagli), "Aynı şeyi iki kez ya da farklı söylüyor olabilir. Tekrarsa birini `gecersiz` yap, ilişkiliyse `bagla`, ayrı konularsa ikisini de `dogrulanan` ile bildir."),
        "baglanabilir": (baglanabilir, "Hiç bağı olmayan kayıt ve aynı konudaki en yakını. İkisini de oku; biri ötekini açıklıyorsa `bagla`, yalnız konu ortaksa geç."),
        "dosyasi_yok": (_dosyasizlar(depo, ilgili, cwd, proje), "Andığı dosya projede yok. Taşındıysa kaydı yenile, iş bittiyse `gecersiz` yap."),
        "kopuk_bag": (kopuk, "Bağın gösterdiği kayıt kasada yok."),
        "eskimis": ([_ad(k) for k in eskimisler(depo, ilgili)], f"{ESKI_GUN} gündür doğrulanmadı. Hâlâ doğruysa `dogrulanan` ile bildir."),
    }
    return {
        "bakilan": len(ilgili),
        "bulgu_sayisi": sum(len(l) for l, _ in bulgular.values()),
        **{ad: {"sayi": len(l), "yapilacak": oneri, "ornek": l[:en_cok]} for ad, (l, oneri) in bulgular.items() if l},
        "not": "Bulgular şüphedir, hüküm değil. Bir kaydı değiştirmeden önce dosyasını oku.",
    }


def dogrula(depo: Depo, kimlikler: list[str]) -> dict:
    """Okunup hâlâ doğru bulunan kayıtlara bugünün tarihini yazar."""
    bugun = depo.simdi().strftime("%Y-%m-%d")
    dosyalar, adlar = {}, []
    with depo.sira(), Indeks(depo) as ind:
        for kimlik in kimlikler:
            k = kayit.bul(ind, kimlik)
            b = depo.oku(k["yol"])
            adlar.append(k["kimlik"])
            if b.ust.get("dogrulandi") != bugun:
                b.ust["dogrulandi"] = bugun
                dosyalar[k["yol"]] = b.metin()
        sha = depo.yaz(dosyalar, f"sinaps: doğrulandı · {len(dosyalar)} kayıt")[0] if dosyalar else None
    return {"dogrulandi": adlar, "commit": sha}


def eskimisler(depo: Depo, kayitlar: list[dict]) -> list[dict]:
    """Ne yazıldığı ne doğrulandığı tarih yakın olan kararlar, eskiden yeniye."""
    sinir = (depo.simdi() - timedelta(days=ESKI_GUN)).strftime("%Y-%m-%d")
    aday = [k for k in kayitlar if k["tur"] == "karar" and "" < k["tarih"] < sinir]
    return sorted((k for k in aday if str(depo.oku(k["yol"]).ust.get("dogrulandi") or "") < sinir), key=lambda k: k["tarih"])


def _dayanagi_yenilendi(depo: Depo, k: dict, eski: dict, bagli: set[frozenset]) -> bool:
    """Yeni dayanağa bağlanmış ya da dayanak düştükten sonra okunup doğrulanmış."""
    if eski["yerine"] and frozenset((k["kimlik"], eski["yerine"])) in bagli:
        return True
    dusme = re.findall(r"^> Geçersiz \((\d{4}-\d\d-\d\d)\)", depo.oku(eski["yol"]).govde, re.M)
    return bool(dusme) and str(depo.oku(k["yol"]).ust.get("dogrulandi") or "") >= dusme[-1]


def _ad(k: dict) -> dict:
    return {"kimlik": k["kimlik"], "baslik": kisalt(k["baslik"], 140)}


def _benzerler(depo: Depo, kayitlar: list[dict], bagli: set[frozenset]) -> list[dict]:
    """Birbirine bağlanmamış, sözcüklerinin çoğu ortak kayıt çiftleri; sayısı ya da olumluluğu farklı olanlar önde.

    İkisi de okunup doğrulanmış çift bir daha gelmez; yeni yazılan benzer kayıt ise yine sorulur.
    """
    kokler, sahipler = {}, defaultdict(list)
    for k in kayitlar:
        kokler[k["kimlik"]] = {kok(s) for s in sozcukler(f"{k['baslik']} {' '.join(json.loads(k['anahtar']))}") if not s.isdigit()}
        for s in kokler[k["kimlik"]]:
            sahipler[s].append(k)
    ortak: dict[tuple[str, str], int] = defaultdict(int)
    yaygin = max(30, len(kayitlar) // 20)  # her yerde geçen kök kimseyi benzer yapmaz, taramayı da yavaşlatır
    for liste in sahipler.values():
        if len(liste) <= yaygin:
            for i, a in enumerate(liste):
                for b in liste[i + 1 :]:
                    if a["tur"] == b["tur"]:
                        ortak[a["kimlik"], b["kimlik"]] += 1
    bul = {k["kimlik"]: k for k in kayitlar}
    ciftler = []
    for (a, b), sayi in ortak.items():
        if sayi < 3 or frozenset((a, b)) in bagli:
            continue
        pay = len(kokler[a] & kokler[b]) / min(len(kokler[a]), len(kokler[b]))
        if pay >= BENZER and not all(depo.oku(bul[k]["yol"]).ust.get("dogrulandi") for k in (a, b)):
            fark = _fark(bul[a]["baslik"], bul[b]["baslik"])
            ciftler.append((bool(fark), pay, {"kayit": _ad(bul[a]), "benzeri": _ad(bul[b]), **({"fark": fark} if fark else {})}))
    return [c for *_, c in sorted(ciftler, key=lambda c: c[:2], reverse=True)]


def _baglanabilirler(ind: Indeks, kayitlar: list[dict], bagli: set[frozenset]) -> list[dict]:
    """Yalnız kalmış kayıtlar için en güçlü aday, güçlüden zayıfa. İki kayıt birbirinin adayıysa çift bir kez gelir."""
    bagi_olan = {k for cift in bagli for k in cift}
    bulunan: dict[frozenset, tuple[float, dict]] = {}
    for k in kayitlar:
        if k["kimlik"] in bagi_olan:
            continue
        for b, ortak in ind.onerilenler(k, 4)[:1]:
            if b["kapsam"] >= 0.35 and len(ortak) >= 4:
                bulunan.setdefault(frozenset((k["kimlik"], b["kimlik"])), (b["kapsam"], {"kayit": _ad(k), "yakini": _ad(b), "ortak": ortak[:6]}))
    return [c for _, c in sorted(bulunan.values(), key=lambda c: -c[0])]


def _fark(a: str, b: str) -> str:
    """Yalnız aynı cümlenin iki hâli gibi duran başlıklarda aranır; yoksa fark, konunun başka olmasındandır."""
    ka, kb = ({kok(s) for s in sozcukler(x) if not s.isdigit()} for x in (a, b))
    if len(ka & kb) < 0.6 * max(len(ka), len(kb), 1):
        return ""
    sa, sb = (set(re.findall(r"\d+(?:[.,]\d+)?", x)) for x in (a, b))
    if sa and sb and not sa & sb:
        return "sayılar farklı"
    oa, ob = (any(_OLUMSUZ.fullmatch(s) for s in re.findall(r"\w+", katla(x))) for x in (a, b))
    return "biri olumlu, biri olumsuz" if oa != ob else ""


def _dosyasizlar(depo: Depo, kayitlar: list[dict], cwd: str | None, proje: str | None) -> list[dict]:
    """Projenin klasörü biliniyorsa: kaydın andığı ama artık bulunmayan dosyalar."""
    if not cwd or not proje:
        return []
    from .surum import Repo

    yer = Path(Repo(cwd).sor("rev-parse", "--show-toplevel") or cwd)
    bulunan = []
    for k in kayitlar:
        if k["proje"] == proje:
            olmayan = [d for d in dict.fromkeys(_DOSYA.findall(depo.oku(k["yol"]).govde)) if ".." not in d and not (yer / d).exists()]
            if olmayan:
                bulunan.append({"kayit": _ad(k), "olmayan": olmayan[:3]})
    return bulunan
