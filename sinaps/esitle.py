"""Kasayı kullanıcının özel git reposuyla iki yönlü eşitler.

Sıra: yereli denetle ve kaydet → uzaktakini al → birleştir → gönder. Karar, ders ve oturumlar ayrı
dosyalar olduğundan iki bilgisayar aynı anda yazabilir. Yalnız üretilen özetler (INDEX.md) çakışırsa
yeniden üretilir; gerçek bir çakışmada birleştirme geri alınır ve kullanıcıya bırakılır.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .depo import OZET, Depo, kilitle
from .gizlilik import GizliVeri, denetle
from .surum import SurumHatasi, adressiz

EN_BUYUK = 50_000_000  # bayt


def esitle(depo: Depo, yon: str = "ikisi", *, sure: float = 25) -> dict:
    """yon: cek | gonder | ikisi. Yanıttaki `durum`: tamam, uzak-yok, engellendi, cakisma ya da hata."""
    r = depo.repo
    if not r.var() or not r.sor("remote", "get-url", "origin"):
        return _sonuc("uzak-yok", "Uzak repo tanımlı değil; `sinaps kur --uzak <adres>` ile özel bir repo bağla.")
    if not r.dal():
        return _sonuc("hata", f"Kasa bir dalda değil, eşitlenmedi. `git -C \"{depo.kok}\" switch main` ile dala dön.")
    # Aynı anda tek eşitleme: gönderen sırasını bekler ki kendi kaydı da gitsin, açılıştaki çekme beklemez.
    with kilitle(depo.yerel("esitleme.sira"), 1 if yon == "cek" else 90) as alindi:
        if not alindi:
            return _sonuc("tamam", "Başka bir oturum şu an eşitliyor.") if yon == "cek" else _sonuc("hata", "Başka bir eşitleme sürüyor; sonraki eşitlemede yeniden denenecek.")
        return _esitle(depo, yon, sure)


def _esitle(depo: Depo, yon: str, sure: float) -> dict:
    r = depo.repo
    if yon != "cek":
        engel = yereli_kaydet(depo)
        if engel:
            return _sonuc("engellendi", engel)
    # Ağ beklerken kasa kilitli kalmaz; kilit yalnız birleştirme sırasında alınır.
    kod, cikti = r.dene("fetch", "--quiet", "origin", sure=sure)
    if kod:
        return _sonuc("hata", f"Uzak repoya ulaşılamadı; kayıtların bu bilgisayarda duruyor. ({adressiz(cikti)[:160]})")
    uzak = f"origin/{r.dal()}"
    if r.sor("rev-parse", "--verify", "--quiet", uzak):
        with depo.sira():
            if not _birlestir(depo, uzak):
                return _sonuc("cakisma", f"Aynı satır iki bilgisayarda da değişmiş. Kayıtların yerinde; `git -C \"{depo.kok}\" merge {uzak}` ile elle birleştir.")
    if yon == "cek":
        return _sonuc("tamam", "Uzaktaki değişiklikler alındı.")
    kod, cikti = r.dene("push", "--quiet", "--set-upstream", "origin", r.dal(), sure=sure)
    if kod:
        return _sonuc("hata", f"Gönderilemedi, sonraki eşitlemede yeniden denenecek. ({adressiz(cikti)[:160]})")
    return _sonuc("tamam", "Eşitlendi.")


def yereli_kaydet(depo: Depo) -> str:
    """Elle yazılmış notları da kaydeder. Gönderilmemesi gereken bir şey varsa nedenini döner."""
    r = depo.repo
    kirli = [k[3:] for k in r.sor("status", "--porcelain", "--untracked-files=all", "--no-renames", "-z").split("\0") if k]
    # Kullanıcının özel klasörü hiçbir koşulda uzağa gitmez; .gitignore silinmiş olsa bile.
    kirli = [y for y in kirli if not depo.gizli(y)]
    for yol in kirli:
        dosya = depo.kok / yol
        if dosya.is_symlink() or not dosya.is_file():
            continue
        if dosya.stat().st_size > EN_BUYUK:
            return f"{yol} çok büyük; .gitignore'a ekle ya da kasadan çıkar."
        try:
            denetle(dosya.read_text(encoding="utf-8"), depo.ayar["kisiselVeri"])
        except GizliVeri as h:
            return f"{yol}: {h}"
        except UnicodeDecodeError:
            continue  # resim gibi ikili dosya
    if kirli:
        with depo.sira():
            r.kaydet(kirli, f"sinaps: eşitleme, {len(kirli)} dosya")
    return ""


def _birlestir(depo: Depo, uzak: str) -> bool:
    r = depo.repo
    if r.dene("merge-base", "--is-ancestor", uzak, "HEAD")[0] == 0:
        return True  # alınacak yeni bir şey yok
    if not r.birlestir(uzak):
        cakisan = [y for y in r.sor("diff", "--name-only", "--diff-filter=U", "-z").split("\0") if y]
        if not cakisan or any(Path(y).name != OZET for y in cakisan):
            r.dene("merge", "--abort")
            return False
        r.yap("checkout", "--ours", "--", *cakisan)
        r.yap("add", "--", *cakisan)
        try:
            r.birlestirmeyi_bitir()
        except SurumHatasi:
            r.dene("merge", "--abort")
            return False
    r.kaydet(depo.ozetle(), "sinaps: klasör özetleri")
    return True


def _sonuc(durum: str, mesaj: str) -> dict:
    return {"durum": durum, "mesaj": mesaj}


def arka_planda(depo: Depo) -> None:
    """Eşitlemeyi ayrı süreçte başlatır; asistan ağı beklemez. Sonuç görünmediğinden hata günlüğe yazılır."""
    if sys.platform == "win32":
        ayrik = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS}
    else:
        ayrik = {"start_new_session": True}
    komut = [sys.executable, str(Path(__file__).resolve().parents[1] / "sinaps.py"), "esitle", "--sessiz", "--kasa", str(depo.kok)]
    try:
        subprocess.Popen(komut, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **ayrik)
    except OSError as h:
        print(f"sinaps: eşitleme başlatılamadı: {h}", file=sys.stderr)
