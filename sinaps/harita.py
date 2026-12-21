"""Kayıtların bağ haritası: tek dosyalık, ağa çıkmayan bir HTML sayfası."""

from __future__ import annotations

import json
from pathlib import Path

from .depo import Depo, degistir
from .belge import BAG_TURLERI
from .dil import kok, sozcukler
from .indeks import KAYIT_TURLERI, Indeks

SAYFA = Path(__file__).with_name("harita.html")


def veri(depo: Depo) -> dict:
    """Düğümler ve bağlar. Bağın gücü: kesin (yazılmış) > oturum (birlikte yazılmış) > oneri (benzer konu)."""
    with Indeks(depo) as ind:
        kayitlar = [k for k in ind.hepsi() if k["tur"] in KAYIT_TURLERI]
        sira = {k["kimlik"]: i for i, k in enumerate(kayitlar)}
        baglar: dict[tuple[int, int], list] = {}

        def ekle(a: str, b: str, guc: str, neden: str) -> None:
            if a in sira and b in sira and a != b:
                cift = (min(sira[a], sira[b]), max(sira[a], sira[b]))
                baglar.setdefault(cift, [*cift, guc, neden])

        for kaynak, hedef, tur, neden in ind.vt.execute(
            "SELECT k.kimlik, b.hedef, b.tur, b.neden FROM bag b JOIN kayit k ON k.no=b.no WHERE k.tur IN ('karar','ders') ORDER BY b.tur='gecer'"
        ).fetchall():
            ekle(kaynak, hedef, "kesin", f"{BAG_TURLERI[tur]}: {neden}" if tur in BAG_TURLERI else "Biri ötekinden söz ediyor ya da yerini aldı")
        birlikte: dict[int, list[str]] = {}
        for no, hedef in ind.vt.execute("SELECT b.no, b.hedef FROM bag b JOIN kayit k ON k.no=b.no WHERE k.tur='oturum' ORDER BY b.hedef").fetchall():
            if hedef in sira:
                birlikte.setdefault(no, []).append(hedef)
        for grup in birlikte.values():
            for a, b in zip(grup, grup[1:]):
                ekle(a, b, "oturum", "Aynı oturumda yazıldı")
        gecerli = [k for k in kayitlar if k["durum"] != "gecersiz"]
        for k in gecerli:
            konu = f"{k['baslik']} {' '.join(json.loads(k['anahtar']))}"
            for b in ind.ara(konu, 5, turler=KAYIT_TURLERI):
                if b["kimlik"] != k["kimlik"] and b["tutan"] >= 3 and b["kapsam"] >= 0.25:
                    ortak = {kok(s): s for s in sozcukler(f"{b['baslik']} {' '.join(json.loads(b['anahtar']))}")}
                    ortak = [s for s in dict.fromkeys(sozcukler(konu)) if kok(s) in ortak][:4]
                    ekle(k["kimlik"], b["kimlik"], "oneri", "Ortak konu: " + ", ".join(ortak) if ortak else "Benzer konu")
    return {
        "kayitlar": [
            {"ad": k["baslik"], "ozet": k["ozet"], "tur": k["tur"], "eski": k["durum"] == "gecersiz", "proje": k["proje"] or "genel",
             "tarih": k["tarih"], "anahtar": json.loads(k["anahtar"])}
            for k in kayitlar
        ],
        "baglar": list(baglar.values()),
    }


def ciz(depo: Depo, hedef: str | None = None) -> Path:
    """Sayfayı yazar ve yolunu döner. Varsayılan yer git'e girmeyen yerel klasördür."""
    yol = Path(hedef).expanduser().resolve() if hedef else depo.yerel("harita.html")
    # "<" kaçışlanır: kayıt metni sayfanın kendi etiketini kapatıp kod çalıştıramaz.
    gomulu = json.dumps(veri(depo), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    degistir(yol, SAYFA.read_text(encoding="utf-8").replace("__VERI__", gomulu), 0o600)
    return yol
