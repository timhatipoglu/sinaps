"""Türkçe metin işlemleri: katlama, sözcüklere ayırma, kök, kısaltma."""

from __future__ import annotations

import re
import unicodedata

# Sorguda ayırt edici olmayan sözcükler, katlanmış yazımla.
BOS_SOZCUKLER = set(
    "acaba ama ancak artik az bana bazi belki ben beni benim bile bir biraz biri biz bize bizim boyle bu buna bunda "
    "bunu bunun cok cunku da daha de degil demek diye dur en eger evet fakat falan gibi hala hangi hani hem hep her "
    "hic icin icinde ile ise iste kadar kendi ki kim lazim mi mu nasil ne neden nedir nerede nicin olan olarak oldu "
    "olmali olmasi olsun olur ona onlar onu onun orada oyle sadece sana sen seni simdi siz sonra su sunu tamam tum "
    "var ve veya ya yani yok yine zaten "
    # sohbet sözleri: isteği taşır, konuyu taşımaz
    "aciklar anlamadim anlat aynen bak bakalim bitmedi bitti boyle bugun devam ederim et goster guzel harika iyi lutfen misin "
    "musun ornek peki saglik sence soyle surdu tekrar tesekkur tesekkurler ver yap yapalim yapar yarin yaz yazar "
    "a an and are as at be by do for from how in is it not of on or that the this to was what with you".split()
)


def katla(metin: str) -> str:
    """Küçük harfe çevirir ve aksanları atar; "IŞIK", "ışık" ve "isik" aynı yazıma iner."""
    ayrik = unicodedata.normalize("NFKD", metin.replace("I", "ı").replace("İ", "i").lower())
    yalin = "".join(h for h in ayrik if not unicodedata.combining(h))
    return unicodedata.normalize("NFC", yalin).replace("ı", "i")


def sozcukler(metin: str) -> list[str]:
    """Aranabilir sözcükler. Latin dışı yazılar (Japonca, Korece…) da korunur."""
    return [s for s in re.findall(r"[^\W_]+", katla(metin)) if len(s) > 1 and s not in BOS_SOZCUKLER]


def kok(sozcuk: str) -> str:
    """Türkçede ekler sona geldiği için sözcüğün başı kök yerine geçer."""
    return sozcuk[:5]


def tek_satir(metin: str) -> str:
    return " ".join(str(metin).split())


def kisalt(metin: str, sinir: int) -> str:
    if len(metin) <= sinir:
        return metin
    return metin[: max(sinir - 1, 0)].rstrip() + "…"


def dosya_adi(metin: str, sinir: int = 60) -> str:
    """Her işletim sisteminde güvenli, okunur ad."""
    ad = "-".join(re.findall(r"[a-z0-9]+", katla(metin)))[:sinir].strip("-")
    return ad or "adsiz"
