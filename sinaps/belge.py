"""Kasadaki Markdown belgesi: üst bilgi, bölümler ve bağlar.

Üst bilgi YAML'ın küçük bir alt kümesidir: her satır `ad: değer`; değer yalın yazı ya da JSON'dur.
Bağlar gövdede durur, böylece Obsidian aynı ağı ek ayar olmadan çizer:

    ## Bağlar

    - dayanır [[2026-12-07-ses-suresi-a1b2]] — ölçüm oradan geliyor
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .dil import katla, tek_satir

# Bağ türü → insanın gördüğü ad. Yön önemlidir: "bu kayıt hedefe dayanır".
BAG_TURLERI = {"dayanir": "dayanır", "gelistirir": "geliştirir", "celisir": "çelişir", "ilgili": "ilgili"}
_BAG_SATIRI = re.compile(r"^- (\S+) \[\[([^\]|#]+)[^\]]*\]\](?: — (.*))?$")
_KOD = re.compile(r" {0,3}(`{3,}|~{3,})(.*)$")
_BAGLANTI = re.compile(r"\[\[([^\]|#]+)")


@dataclass
class Belge:
    ust: dict = field(default_factory=dict)
    govde: str = ""

    @classmethod
    def coz(cls, metin: str) -> "Belge":
        satirlar = metin.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
        if satirlar[0] != "---" or "---" not in satirlar[1:]:
            return cls({}, "\n".join(satirlar))
        bitis = satirlar.index("---", 1)
        ust = {}
        for satir in satirlar[1:bitis]:
            ad, ayrac, deger = satir.partition(":")
            if ayrac and ad and not ad[0].isspace() and ad[0] not in "-#":
                ust[ad.strip()] = _degeri_coz(deger.strip())
        return cls(ust, "\n".join(satirlar[bitis + 1 :]))

    def metin(self) -> str:
        ust = "".join(f"{ad}: {_degeri_yaz(d)}\n" for ad, d in self.ust.items() if d is not None)
        return f"---\n{ust}---\n{self.govde.lstrip(chr(10)).rstrip()}\n"

    def bolumler(self) -> list[tuple[str, str]]:
        """(başlık, içerik) çiftleri; ilk `##` öncesi başlıksız ("") sayılır."""
        parcalar = [("", [])]
        satirlar = self.govde.split("\n")
        kod = _kod_satirlari(satirlar)
        for i, satir in enumerate(satirlar):
            if satir.startswith("## ") and i not in kod:
                parcalar.append((satir[3:].strip(), []))
            else:
                parcalar[-1][1].append(satir)
        return [(baslik, "\n".join(icerik).strip()) for baslik, icerik in parcalar]

    def bolum(self, *adlar: str) -> str:
        """Adı verilenlerden ilk bulunan bölümün içeriği."""
        hepsi = {katla(b): i for b, i in reversed(self.bolumler())}
        return next((hepsi[katla(a)] for a in adlar if hepsi.get(katla(a))), "")

    def bolum_koy(self, ad: str, icerik: str) -> None:
        """Bölümü değiştirir; yoksa sona ekler."""
        yeni, konuldu = [], False
        for baslik, eski in self.bolumler():
            if katla(baslik) == katla(ad) and baslik:
                eski, konuldu = icerik.strip(), True
            yeni.append(f"## {baslik}\n\n{eski}" if baslik else eski)
        if not konuldu:
            yeni.append(f"## {ad}\n\n{icerik.strip()}")
        self.govde = "\n\n".join(p for p in yeni if p) + "\n"

    def baglar(self) -> list[tuple[str, str, str]]:
        """Nedeni yazılmış bağlar: (tür, hedef kimliği, neden)."""
        ters = {katla(ad): tur for tur, ad in BAG_TURLERI.items()}
        bulunan = (_BAG_SATIRI.match(s) for s in self.bolum("Bağlar").split("\n"))
        return [(ters.get(katla(m[1]), "ilgili"), m[2].rsplit("/", 1)[-1], m[3] or "") for m in bulunan if m]

    def baglantilar(self) -> list[str]:
        """Gövdede geçen bütün [[kimlik]] hedefleri."""
        return list(dict.fromkeys(h.strip().rsplit("/", 1)[-1] for h in _BAGLANTI.findall(self.govde)))

    def ilk_cumle(self) -> str:
        for satir in self.govde.split("\n"):
            if satir.strip() and satir[0] not in "#<>-|":
                return tek_satir(satir)
        return ""


def _kod_satirlari(satirlar: list[str]) -> set[int]:
    """Kapanmış kod bloklarının içindeki satırlar. Kapanışı unutulmuş blok belgenin kalanını yutmaz."""
    icinde, acilis, isaret = set(), 0, ""
    for i, satir in enumerate(satirlar):
        m = _KOD.match(satir)
        if m and not isaret:
            acilis, isaret = i, m[1]
        elif m and m[1].startswith(isaret) and not m[2].strip():
            icinde.update(range(acilis, i))
            isaret = ""
    return icinde


def bag_satiri(tur: str, hedef: str, neden: str) -> str:
    return f"- {BAG_TURLERI[tur]} [[{hedef}]]" + (f" — {tek_satir(neden)}" if neden else "")


def _degeri_coz(ham: str):
    if not ham:
        return None
    try:
        return json.loads(ham)
    except ValueError:
        pass
    if ham[0] == "[" and ham[-1] == "]":  # elle yazılmış liste: [a, b]
        return [p.strip(" '\"") for p in ham[1:-1].split(",") if p.strip(" '\"")]
    return ham.strip("'")


def _degeri_yaz(deger) -> str:
    # Geri okununca aynı dizeyi veren yalın yazı tırnaksız kalır; dosya elle de okunur.
    if isinstance(deger, str) and re.fullmatch(r"[\w./-]+", deger) and _degeri_coz(deger) == deger:
        return deger
    return json.dumps(deger, ensure_ascii=False)
