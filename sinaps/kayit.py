"""Kalıcı kayıtlar: karar ve ders. Nedensiz karar yazılmaz; eskiyen silinmez, yenisine bağlanır."""

from __future__ import annotations

import secrets
from pathlib import PurePosixPath

from .belge import BAG_TURLERI, Belge, bag_satiri
from .depo import Depo
from .dil import dosya_adi, katla, kisalt, tek_satir
from .indeks import KAYIT_TURLERI, Indeks

# tür → (gerekçe bölümünün adı, klasör, gerekçede beklenen)
_BICIM = {
    "karar": ("Neden", "kararlar", "hangi sorunu çözdüğünü ve öteki yolun neden seçilmediğini yaz"),
    "ders": ("Bağlam", "dersler", "ne olduğunu ve bir dahakine ne yapılacağını yaz"),
}


class KayitHatasi(ValueError):
    pass


def durum_yolu(depo: Depo, proje: str) -> str:
    return depo.yeri("projeler", proje, "DURUM.md")


def yaz(
    depo: Depo, tur: str, baslik: str, gerekce: str, anahtar: list[str], *,
    proje: str | None = None, yerini_aldigi: list[str] | None = None, baglar: list[dict] | None = None,
    secenekler: str = "", istemci: str = "", oturum: str = "",
) -> dict:
    """Yeni karar ya da ders. Yanıttaki `yakin`, bağlanabilecek ya da çelişebilecek geçerli kayıtlardır."""
    bolum, klasor, beklenen = _BICIM[tur]
    baslik, gerekce = tek_satir(baslik), gerekce.strip()
    anahtar = [a for a in map(tek_satir, anahtar or []) if a]
    if len(baslik) < 8:
        raise KayitHatasi(f"Başlık çok kısa; {tur} tek cümleyle anlaşılmalı.")
    if len(tek_satir(gerekce)) < 20:
        raise KayitHatasi(f"`{katla(bolum)}` çok kısa: {beklenen}.")
    if len(anahtar) < 2:
        raise KayitHatasi("En az iki anahtar sözcük gerekli: bu bilgiyi arayan biri başlıkta geçmeyen hangi sözcükleri yazardı?")

    with depo.sira(), Indeks(depo) as ind:
        ayni = next((k for k in ind.hepsi(tur, proje=proje, gecerli=True) if katla(k["baslik"]) == katla(baslik)), None)
        if ayni:
            return {"kimlik": ayni["kimlik"], "dosya": ayni["yol"], "yeni": False, "not": "Bu başlıkla geçerli bir kayıt zaten var."}
        eskiler = [bul(ind, k, (tur,)) for k in yerini_aldigi or []]
        bag_satirlari = [_bag_hazirla(ind, b) for b in baglar or []]

        an = depo.simdi()
        bugun = f"{an:%Y-%m-%d}"
        kimlik = f"{bugun}-{dosya_adi(baslik, 40)}-{secrets.token_hex(2)}"
        if proje:
            yol = depo.yeri("projeler", proje, klasor, kimlik + ".md")
        else:
            yol = depo.yeri("kararlar" if tur == "karar" else "notlar", *(["dersler"] if tur == "ders" else []), kimlik + ".md")
        b = Belge(
            {
                "title": baslik, "type": tur, "durum": "aktif", "proje": proje, "created": bugun, "an": an.isoformat(), "anahtar": anahtar,
                "gecersiz_kilar": [e["kimlik"] for e in eskiler] or None, "istemci": istemci or None, "oturum": oturum or None,
            },
            f"# {baslik}\n",
        )
        b.bolum_koy(bolum, gerekce)
        if secenekler.strip():
            b.bolum_koy("Değerlendirilen seçenekler", secenekler)
        if eskiler:
            b.bolum_koy("Yerini aldığı", "\n".join(f"- [[{e['kimlik']}]]" for e in eskiler))
        if bag_satirlari:
            b.bolum_koy("Bağlar", "\n".join(bag_satirlari))

        dosyalar = {yol: b.metin()}
        if proje and not depo.var(durum_yolu(depo, proje)):
            dosyalar[durum_yolu(depo, proje)] = proje_belgesi(proje, bugun).metin()
        for e in eskiler:
            dosyalar[e["yol"]] = _emekli(depo.oku(e["yol"]), bugun, kimlik, "").metin()
        sha, uyarilar = depo.yaz(dosyalar, f"sinaps: {tur} · {kisalt(baslik, 60)}", yeni=(yol,))

        disarida = {kimlik, *(e["kimlik"] for e in eskiler), *(b_[1] for b_ in b.baglar())}
        yakin = [k for k in ind.ara(f"{baslik} {' '.join(anahtar)}", 8, turler=KAYIT_TURLERI) if k["kimlik"] not in disarida and k["tutan"] >= 3 and k["kapsam"] >= 0.2]
    sonuc = {"kimlik": kimlik, "dosya": yol, "yeni": True, "commit": sha}
    if eskiler:
        sonuc["yerini_aldigi"] = [e["kimlik"] for e in eskiler]
    if uyarilar:
        sonuc["uyarilar"] = uyarilar
    if yakin:
        sonuc["yakin"] = [{"kimlik": k["kimlik"], "baslik": kisalt(k["baslik"], 140)} for k in yakin[:3]]
        sonuc["yapilacak"] = "Gerçekten ilişkili olanı `bagla` ile nedenini yazarak bağla; bu kayıt birinin yerini alıyorsa `gecersiz` çağır. İlişki yoksa geç."
    return sonuc


def proje_belgesi(proje: str, gun: str) -> Belge:
    b = Belge({"title": f"{proje} — durum", "type": "proje", "durum": "aktif", "proje": proje, "created": gun, "updated": gun}, f"# {proje}\n")
    b.bolum_koy("Durum", "Yeni açıldı.")
    b.bolum_koy("Sırada", "—")
    return b


def gecersiz(depo: Depo, eski: str, yeni: str | None = None, neden: str = "") -> dict:
    """Kaydı emekliye ayırır: dosya kalır, aramadan ve açılış paketinden düşer."""
    with depo.sira():
        with Indeks(depo) as ind:
            e = bul(ind, eski)
            y = bul(ind, yeni) if yeni else None
        if y and y["kimlik"] == e["kimlik"]:
            raise KayitHatasi("Bir kayıt kendi yerini alamaz.")
        if not y and len(tek_satir(neden)) < 10:
            raise KayitHatasi("Yerini alan kayıt yoksa neden geçersiz olduğunu yaz.")
        if e["durum"] == "gecersiz":
            return {"kimlik": e["kimlik"], "degisti": False}
        b = _emekli(depo.oku(e["yol"]), depo.simdi().strftime("%Y-%m-%d"), y and y["kimlik"], neden)
        sha, _ = depo.yaz({e["yol"]: b.metin()}, f"sinaps: geçersiz · {kisalt(e['baslik'], 60)}")
    return {"kimlik": e["kimlik"], "degisti": True, "commit": sha}


def bagla(depo: Depo, kaynak: str, hedef: str, tur: str, neden: str) -> dict:
    """İki kaydı nedeniyle bağlar. Bağ kaynağın dosyasında durur, iki yönden de izlenir."""
    with depo.sira():
        with Indeks(depo) as ind:
            k = bul(ind, kaynak)
            satir = _bag_hazirla(ind, {"kimlik": hedef, "tur": tur, "neden": neden}, k["kimlik"])
        b = depo.oku(k["yol"])
        yeni_hedef = satir.split("[[")[1].split("]]")[0]
        kalan = [bag_satiri(t, h, n) for t, h, n in b.baglar() if h != yeni_hedef]  # aynı hedefe ikinci bağ eskisini günceller
        b.bolum_koy("Bağlar", "\n".join([*kalan, satir]))
        sha, _ = depo.yaz({k["yol"]: b.metin()}, f"sinaps: bağ · {kisalt(k['baslik'], 60)}")
    return {"kaynak": k["kimlik"], "hedef": yeni_hedef, "tur": tur, "commit": sha}


def bul(ind: Indeks, kimlik: str, turler: tuple[str, ...] = KAYIT_TURLERI) -> dict:
    k = ind.bul(str(kimlik))
    if not k or k["tur"] not in turler:
        raise KayitHatasi(f"Böyle bir kayıt yok: {kisalt(str(kimlik), 90)}. Kimliği `ara` sonucundan al.")
    return k


def _bag_hazirla(ind: Indeks, bag: dict, kaynak: str = "") -> str:
    tur = katla(str(bag.get("tur") or "ilgili"))
    neden = tek_satir(bag.get("neden") or "")
    if tur not in BAG_TURLERI:
        raise KayitHatasi(f"Bilinmeyen bağ türü: {tur}. Seçenekler: {', '.join(BAG_TURLERI)}")
    if len(neden) < 8:
        raise KayitHatasi("Bağın nedenini yaz: bu iki kayıt neden birlikte okunmalı?")
    hedef = bul(ind, bag.get("kimlik") or "")["kimlik"]
    if hedef == kaynak:
        raise KayitHatasi("Bir kayıt kendine bağlanamaz.")
    return bag_satiri(tur, hedef, neden)


def _emekli(b: Belge, gun: str, yerine: str | None, neden: str) -> Belge:
    b.ust["durum"] = "gecersiz"
    if yerine:
        b.ust["yerine"] = PurePosixPath(yerine).stem
    son = f"yerini [[{yerine}]] aldı" if yerine else tek_satir(neden)
    b.govde = f"{b.govde.rstrip()}\n\n> Geçersiz ({gun}): {son}\n"
    return b
