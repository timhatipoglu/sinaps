"""İstemcinin belirli anlarda çağırdığı uçlar.

Kanca yardımcıdır: ne olursa olsun asistanın işini durdurmaz, hatasını yalnız stderr'e yazar.
"""

from __future__ import annotations

import json
import sys

from . import esitle
from .belge import BAG_TURLERI
from .depo import Depo
from .dil import kisalt, sozcukler
from .indeks import KAYIT_TURLERI, Indeks
from .oturum import OTOMATIK, TASLAK, Oturum, acilis, eskileri_sil, kapat
from .saglik import hata_yaz

ILK_ILETIDE, SONRAKI_ILETIDE, KOMSU = 4, 2, 2
# Zayıf eşleşme gösterilmez. Kanıt iki türlü yeterli sayılır: iki sözcük kaydın başlığında ya da anahtarlarında
# geçer ve iletinin en az %35'ini karşılar; ya da üç sözcük tutar, biri başlıktadır ve pay %30'dur (uzun sorular).
# Değerler gerçek kasada seçildi; pay kasanın boyundan bağımsızdır.
YETERLI = ((2, 2, 0.35), (3, 1, 0.30))  # (tutan, başlıkta, kapsam)


def ilgililer(depo: Depo, o: Oturum, ileti: str) -> str:
    """İletiyle ilgili kayıtlar ve onlara bağlı olanlar. Emin değilse boş döner; alakasız kayıt zarardır."""
    butce = depo.ayar["butce"]
    kalan = min(butce["ilgili"], butce["oturum"] - o.veri.get("eklenenKarakter", 0))
    if len(sozcukler(ileti)) < 2 or ileti.lstrip().startswith(OTOMATIK) or kalan < 200:
        return ""
    verilen: list[str] = o.veri.setdefault("eklenenler", [])
    en_cok = SONRAKI_ILETIDE if verilen else ILK_ILETIDE
    satirlar: list[str] = []

    def ekle(kimlik: str, satir: str) -> bool:
        nonlocal kalan
        if kimlik in verilen or len(satir) + 1 > kalan:
            return False
        kalan -= len(satir) + 1
        satirlar.append(satir)
        verilen.append(kimlik)
        return True

    with Indeks(depo) as ind:
        bulunan = [k for k in ind.ara(ileti, 8, turler=(*KAYIT_TURLERI, "not"), proje=o.proje) if guclu(k)]
        secilen = [k for k in bulunan if k["puan"] >= bulunan[0]["puan"] * 0.65][:en_cok]
        for k in secilen:
            if ekle(k["kimlik"], f"- [{k['tur']}] {kisalt(k['baslik'], 220)} — {kisalt(k['ozet'], 150)} ({k['yol']})"):
                for b in ind.komsular(k)[:KOMSU]:
                    ekle(b["kimlik"], f"  ↳ {iliski_adi(b)} [{b['tur']}] {kisalt(b['baslik'], 130)} ({b['kimlik']})")
    if not satirlar:
        return ""
    metin = "sinaps: iletiyle ilgili olabilecek kayıtlar (ayrıntı için dosyayı oku):\n" + "\n".join(satirlar)
    o.veri["eklenenKarakter"] = o.veri.get("eklenenKarakter", 0) + len(metin)
    return metin


def guclu(k: dict) -> bool:
    return any(k["tutan"] >= t and k["baslikta"] >= b and k["kapsam"] >= p for t, b, p in YETERLI)


def iliski_adi(b: dict) -> str:
    ad = BAG_TURLERI.get(b["iliski"], "bağlı")
    return f"{ad} ({kisalt(b['aciklama'], 60)})" if b["aciklama"] else ad


def _basla(depo: Depo, g: dict, istemci: str) -> str:
    uyari = ""
    if depo.ayar["esitleme"]:
        s = esitle.esitle(depo, "cek", sure=8)
        uyari = "" if s["durum"] in ("tamam", "uzak-yok") else f"Eşitleme: {s['mesaj']}"
        depo.ayari_yukle()
    klasor = g.get("cwd") or "."
    o = Oturum.istemciden(depo, str(g.get("session_id") or "")) if g.get("source") in ("compact", "resume") else None
    if o and o.ayni_is(klasor):
        o.surdur(g.get("transcript_path"), sikisti=g["source"] == "compact")
    else:
        o = Oturum.ac(depo, klasor, istemci, g.get("session_id"), g.get("transcript_path"))
    return _ekle("SessionStart", acilis(depo, o, uyari))


def _ileti(depo: Depo, o: Oturum, g: dict) -> str | None:
    ileti = str(g.get("prompt") or "")
    o.istek_ekle(ileti)
    metin = ilgililer(depo, o, ileti)
    if not metin:
        return None
    o.sakla()
    return _ekle("UserPromptSubmit", metin)


def _dur(depo: Depo, o: Oturum, g: dict) -> str | None:
    """Çok dosya değişmiş ama kayıt yazılmamışsa oturumda bir kez hatırlatır."""
    h = depo.ayar["hatirlatma"]
    if g.get("stop_hook_active") or o.veri.get("hatirlatildi") or not h["durdurmaEngeli"] or o.kaydi_var():
        return None
    sayi = len(o.degisenler(hizli=True))
    if sayi < h["dosyaEsigi"]:
        return None
    o.veri["hatirlatildi"] = True
    o.sakla()
    return json.dumps({"decision": "block", "reason": (
        f"sinaps: {sayi} dosya değişti, bu oturumun kaydı yok. `kapat` aracını {o.kimlik} kimliğiyle çağırıp ne yapıldığını, "
        "kararları nedenleriyle, dersleri ve sıradaki işi yaz; sonra bitir."
    )}, ensure_ascii=False)


def _sikis(depo: Depo, o: Oturum, g: dict) -> None:
    """Uzun sohbet özetlenmeden önce: son istekler bu makinede tutulur, değişen dosyalar kasaya taslak yazılır."""
    degisen = o.degisenler(hizli=True)  # döküm okunabiliyorsa yalnız ona güvenilir; git, başka oturumun işini de gösterirdi
    o.veri["sikisma"] = {"istekler": o.veri.get("istekler", []), "degisen": degisen}
    o.sakla()
    _taslak(depo, o, degisen, "sohbet özetlendi, asistan henüz kayıt bırakmadı")


def _taslak(depo: Depo, o: Oturum, degisen: list[str], neden: str) -> None:
    if degisen and not o.kaydi_var():
        ek = f" ve {len(degisen) - 20} dosya daha" if len(degisen) > 20 else ""
        kapat(depo, o.kimlik, f"{TASLAK} {neden}. Değişenler: {', '.join(degisen[:20])}{ek}", "—", taslak=True)


def _bitir(depo: Depo, o: Oturum, g: dict) -> None:
    try:
        if not o.kaydi_var():
            _taslak(depo, o, o.degisenler(), "asistan kayıt bırakmadı")
    finally:
        eskileri_sil(depo)
        if depo.ayar["esitleme"]:
            esitle.arka_planda(depo)


def _ekle(olay: str, metin: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": olay, "additionalContext": metin}}, ensure_ascii=False)


def calistir(olay: str, girdi: dict, kasa: str, istemci: str = "claude-code") -> str | None:
    """İstemciye verilecek JSON ya da söyleyecek bir şey yoksa None."""
    depo = None
    try:
        depo = Depo(kasa)
        if olay == "oturum-basi":
            return _basla(depo, girdi, istemci)
        o = Oturum.istemciden(depo, str(girdi.get("session_id") or ""))
        return {"mesaj": _ileti, "dur": _dur, "sikisma": _sikis, "oturum-sonu": _bitir}[olay](depo, o, girdi) if o else None
    except Exception as h:  # noqa: BLE001 — kanca asistanı asla bozmaz
        print(f"sinaps kanca {olay}: {h}", file=sys.stderr)
        if depo:
            hata_yaz(depo, f"kanca {olay}", h)
        return None
