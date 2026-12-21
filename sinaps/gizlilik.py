"""Kasaya sır ve kişisel veri girmesini önler.

Bulunan değer hiçbir iletiye konmaz; yalnız türü ve satırı söylenir. Kimlik, IBAN ve kart numaraları
yalnız biçimle değil sağlama hesabıyla tanınır, böylece rastgele uzun sayılar takılmaz.
"""

from __future__ import annotations

import re

from .dil import katla

# Bilinen anahtar önekleri: (önek, önekten sonra beklenen en az uzunluk, ad)
_ONEKLER = [
    ("sk-ant-", 20, "model anahtarı"),
    ("sk-", 32, "model anahtarı"),
    ("sk_live_", 20, "ödeme anahtarı"),
    ("rk_live_", 20, "ödeme anahtarı"),
    ("sk_", 40, "ses servisi anahtarı"),
    ("AKIA", 16, "AWS erişim anahtarı"),
    ("ASIA", 16, "AWS erişim anahtarı"),
    ("ghp_", 30, "GitHub jetonu"),
    ("gho_", 30, "GitHub jetonu"),
    ("ghu_", 30, "GitHub jetonu"),
    ("ghs_", 30, "GitHub jetonu"),
    ("ghr_", 30, "GitHub jetonu"),
    ("github_pat_", 20, "GitHub jetonu"),
    ("glpat-", 20, "GitLab jetonu"),
    ("xoxa-", 10, "Slack jetonu"),
    ("xoxb-", 10, "Slack jetonu"),
    ("xoxp-", 10, "Slack jetonu"),
    ("xoxs-", 10, "Slack jetonu"),
    ("AIza", 30, "Google anahtarı"),
    ("hf_", 30, "Hugging Face jetonu"),
]
_PARCA = re.compile(r"[A-Za-z0-9_-]{14,}")
_JETON = re.compile(r"(?<![\w.])[\w-]{12,}\.[\w-]{12,}\.[\w-]{12,}")
_BOT = re.compile(r"(?<!\d)\d{8,11}:[\w-]{30,}")
_BASLIK = re.compile(r"\bbearer +(\S{24,})", re.I)
_ADRES = re.compile(r"://[^\s/:@]+:([^\s/@]{6,})@")
_OZEL_ANAHTAR = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----\s+\S")
# "ad = değer" biçimi; değerden sonra cümle sürüyorsa sır sayılmaz.
_ATAMA = re.compile(r"([\w.-]+)\s*[:=]\s*[\"'`]?([^\s\"'`,;]{6,})[\"'`]?\s*(?:[,;)}]|$)")
_PAROLA_ADI = ("parola", "sifre", "password", "passwd", "pwd")
_JETON_ADI = ("apikey", "secret", "token", "privatekey", "accesskey")

_TC = re.compile(r"(?<![\w.])[1-9]\d{10}(?![\w])")
_IBAN = re.compile(r"\bTR\d{2}(?: ?\d){22}\b")
_KART = re.compile(r"(?<![\w-])[2-69](?:[ -]?\d){14,15}(?![\w-])")
_TELEFON = re.compile(r"(?<!\w)(?:\+90 ?|0)\(?5\d{2}\)?(?:[ -]?\d){7}(?!\w)")
_EPOSTA = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


class GizliVeri(ValueError):
    """Yazılması engellenen içerik. İletide değer değil, tür ve satır durur."""

    def __init__(self, bulgular: list[tuple[int, str]]):
        self.bulgular = bulgular
        super().__init__("Gizli veri bulundu, hiçbir şey yazılmadı: " + "; ".join(f"{s}. satırda {ad}" for s, ad in bulgular))


def _karisik(deger: str) -> bool:
    return any(h.isdigit() for h in deger) and any(h.isalpha() for h in deger)


def _satirdaki_sir(satir: str) -> str | None:
    for parca in _PARCA.findall(satir):
        for onek, en_az, ad in _ONEKLER:
            if parca.startswith(onek) and len(parca) - len(onek) >= en_az and _karisik(parca[len(onek) :]):
                return ad
    if any(j.startswith("eyJ") for j in _JETON.findall(satir)):
        return "oturum jetonu (JWT)"
    if _BOT.search(satir):
        return "bot jetonu"
    if _ADRES.search(satir):
        return "adres içinde parola"
    baslik = _BASLIK.search(satir)
    if baslik and _karisik(baslik[1]):
        return "erişim jetonu"
    for ad, deger in _ATAMA.findall(satir):
        yalin = re.sub(r"[_.-]", "", katla(ad))
        if not _karisik(deger):
            continue
        if any(p in yalin for p in _PAROLA_ADI):
            return "parola"
        if len(deger) >= 16 and any(j in yalin for j in _JETON_ADI):
            return "anahtar ya da jeton"
    return None


def sirlar(metin: str) -> list[tuple[int, str]]:
    bulgu = [(no, ad) for no, satir in enumerate(metin.split("\n"), 1) if (ad := _satirdaki_sir(satir))]
    bulgu += [(metin.count("\n", 0, m.start()) + 1, "özel anahtar") for m in _OZEL_ANAHTAR.finditer(metin) if "\n" in m[0]]
    return sorted(set(bulgu))


def tc_mi(no: str) -> bool:
    r = [int(h) for h in no]
    onuncu = (sum(r[0:9:2]) * 7 - sum(r[1:8:2])) % 10
    return onuncu == r[9] and sum(r[:10]) % 10 == r[10]


def iban_mi(no: str) -> bool:
    s = no.replace(" ", "")
    return int("".join(str(int(h, 36)) for h in s[4:] + s[:4])) % 97 == 1


def kart_mi(no: str) -> bool:
    toplam = 0
    for i, h in enumerate(reversed(re.sub(r"\D", "", no))):
        k = int(h) * (1 + i % 2)
        toplam += k - 9 if k > 9 else k
    return toplam % 10 == 0


def kisisel(metin: str) -> list[tuple[int, str, str]]:
    """(satır, ayar adı, görünen ad)"""
    bulgu = []
    for no, satir in enumerate(metin.split("\n"), 1):
        if any(tc_mi(t) for t in _TC.findall(satir)):
            bulgu.append((no, "tc", "TC kimlik numarası"))
        if any(iban_mi(t) for t in _IBAN.findall(satir)):
            bulgu.append((no, "iban", "IBAN"))
        if any(kart_mi(t) for t in _KART.findall(satir)):
            bulgu.append((no, "kart", "kart numarası"))
        if _TELEFON.search(satir):
            bulgu.append((no, "telefon", "telefon numarası"))
        if any(not e.startswith("git@") for e in _EPOSTA.findall(satir)):
            bulgu.append((no, "eposta", "e-posta adresi"))
    return bulgu


def denetle(metin: str, kural: dict) -> list[str]:
    """Yasak veri varsa GizliVeri fırlatır; yalnız uyarılacakları döner."""
    engel, uyari = sirlar(metin), []
    for no, anahtar, ad in kisisel(metin):
        tutum = kural.get(anahtar, "engelle")
        if tutum == "engelle":
            engel.append((no, ad))
        elif tutum == "uyar":
            uyari.append(ad)
    if engel:
        raise GizliVeri(sorted(engel))
    return [f"Metinde {ad} var; kasa paylaşılıyorsa çıkar." for ad in dict.fromkeys(uyari)]
