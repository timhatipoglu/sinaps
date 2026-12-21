"""Kasa ayarı: `sinaps.json`. Dosyada yalnız varsayılandan ayrılan değerlerin durması yeter."""

from __future__ import annotations

import json
from pathlib import Path

DOSYA = "sinaps.json"
SEMA = 1


class AyarHatasi(ValueError):
    pass


def varsayilan() -> dict:
    return {
        "sema": SEMA,
        "roller": {
            "kurallar": "SINAPS.md",
            "hafiza": "hafiza.md",
            "projeler": "projeler",
            "kararlar": "kararlar",
            "notlar": "notlar",
            "oturumlar": "oturumlar",
            "kisisel": "kisisel",
        },
        "yasak": {"yazilamaz": ["kisisel"], "aranmaz": ["kisisel"]},
        "repolar": {},  # git uzak adresi ya da klasör adı → proje adı
        "saatDilimi": None,
        "esitleme": False,
        # Asistana giden metnin üst sınırları, karakter. Kasa büyüse de bunlar büyümez.
        "butce": {"acilis": 3000, "ilgili": 1300, "oturum": 12000, "hafizaSatir": 100},
        "hatirlatma": {"dosyaEsigi": 8, "durdurmaEngeli": True},
        # "engelle": yazılmaz · "uyar": yazılır, uyarı döner · "kapali": bakılmaz
        "kisiselVeri": {"tc": "engelle", "iban": "engelle", "kart": "engelle", "telefon": "uyar", "eposta": "uyar"},
    }


def ustune(taban: dict, ek: dict) -> dict:
    """İç içe sözlükleri birleştirir; `ek` kazanır."""
    return {
        ad: ustune(taban[ad], ek[ad]) if isinstance(taban.get(ad), dict) and isinstance(ek.get(ad), dict) else ek.get(ad, taban.get(ad))
        for ad in [*taban, *(a for a in ek if a not in taban)]
    }


def ham_oku(kok: Path) -> dict:
    try:
        veri = json.loads((kok / DOSYA).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as h:
        raise AyarHatasi(f"{DOSYA} geçerli JSON değil: {h}") from h
    if not isinstance(veri, dict):
        raise AyarHatasi(f"{DOSYA} içinde bir JSON nesnesi bekleniyor")
    return veri


def ham_metin(veri: dict) -> str:
    return json.dumps(veri, ensure_ascii=False, indent=2) + "\n"
