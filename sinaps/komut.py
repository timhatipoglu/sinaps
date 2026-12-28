"""Komut satırı."""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser

from . import __version__


def _virgullu(metin: str) -> list[str]:
    return [p.strip() for p in metin.split(",") if p.strip()]


def _ayristirici() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sinaps", description="Asistanların için bağlı ve yerel hafıza.")
    p.add_argument("--surum", action="version", version=__version__)
    alt = p.add_subparsers(dest="komut", required=True, metavar="komut")
    kasali = argparse.ArgumentParser(add_help=False)
    kasali.add_argument("--kasa", default=os.environ.get("SINAPS_KASA"), help="kasa klasörü (varsayılan: SINAPS_KASA)")

    def ekle(ad: str, yardim: str, *secenekler: tuple, kasa: bool = True) -> None:
        k = alt.add_parser(ad, help=yardim, parents=[kasali] if kasa else [])
        for *adlar, ayar in secenekler:
            k.add_argument(*adlar, **ayar)

    acik = {"action": "store_true"}
    ekle("kur", "kasayı hazırla, asistanları bağla", ("--dene", {**acik, "help": "yalnız ne yapılacağını göster"}),
         ("--uzak", {"help": "eşitleme için özel git reposu"}), ("--istemci", {"action": "append", "choices": ["claude", "codex", "cursor", "antigravity"]}))
    ekle("kaldir", "asistan bağlantılarını geri al", ("--dene", acik), kasa=False)
    ekle("baglam", "açılış paketini göster", ("--cwd", {"default": os.getcwd()}), ("--istemci", {"default": "elle"}))
    ekle("ara", "hafızada ara", ("sorgu", {"nargs": "+"}), ("--tur", {}), ("--gecersizler", acik), ("-n", {"type": int, "default": 6}),
         ("--yalniz-proje", {**acik, "help": "yalnız bu klasörün projesi ve genel kayıtlar"}), ("--cwd", {}))
    ekle("oku", "bir kaydın tamamını göster", ("kimlik", {}))
    for tur, gerekce in (("karar", "--neden"), ("ders", "--baglam")):
        ekle(tur, f"{tur} kaydet", (f"--{tur}", {"required": True, "dest": "baslik"}), (gerekce, {"required": True, "dest": "gerekce"}),
             ("--anahtar", {"required": True, "help": "virgülle ayır"}), ("--proje", {}), ("--gecersiz-kilar", {"default": ""}))
    ekle("bagla", "iki kaydı bağla", ("kaynak", {}), ("hedef", {}), ("--tur", {"default": "ilgili"}), ("--neden", {"required": True}))
    ekle("gecersiz", "eskiyen kaydı geçersiz say", ("eski", {}), ("--yeni", {}), ("--neden", {"default": ""}))
    ekle("kapat", "oturumu kaydet (JSON okur)", ("--kimlik", {"required": True}), ("--girdi", {"default": "-"}))
    ekle("esitle", "uzak repoyla eşitle", ("--yon", {"choices": ["cek", "gonder", "ikisi"], "default": "ikisi"}), ("--sessiz", {**acik, "help": argparse.SUPPRESS}))
    ekle("harita", "bağları gezilebilir haritada göster", ("--cikti", {"help": "HTML dosyasının yeri"}), ("--ac", {**acik, "help": "tarayıcıda aç"}))
    ekle("saglik", "hafızanın ve bağlantıların durumunu ölç")
    ekle("yedekle", "kasayı tek dosya olarak yedekle", ("--yer", {"required": True, "help": "yedeğin yazılacağı klasör, ör. dış disk"}),
         ("--hepsi", {**acik, "help": "elle yazılmış notları da önce kaydet"}))
    ekle("denetle", "çelişen, tekrarlanan ve eskiyen kayıtları bul", ("--cwd", {"default": os.getcwd()}), ("--hepsi", {**acik, "help": "yalnız bu proje değil, bütün kasa"}),
         ("--dogrulanan", {"default": "", "help": "hâlâ doğru olan kayıtlar, virgülle ayır"}), ("-n", {"type": int, "default": 5}))
    ekle("zaman", "son günlerde ne oldu; --kimlik ile bir kaydın öncesi ve sonrası", ("--gun", {"type": int, "default": 7}), ("--kimlik", {}),
         ("--cwd", {"help": "yalnız bu klasörün projesi"}), ("-n", {"type": int, "default": 5}))
    ekle("gozden-gecir", "haftalık gözden geçirme: ne oldu, ne yarım kaldı, ne düzeltilmeli", ("--gun", {"type": int, "default": 7}), ("-n", {"type": int, "default": 3}))
    ekle("geri-al", "bir yazmayı geri al; commit verilmezse son yazmaları listele", ("commit", {"nargs": "?"}))
    ekle("ozet", "klasör özetlerini yenile")
    ekle("mcp", "MCP sunucusu")
    ekle("kanca", "istemci kancası", ("olay", {"choices": ["oturum-basi", "mesaj", "dur", "sikisma", "oturum-sonu"]}), ("--istemci", {"default": "claude-code"}))
    return p


def _isle(a: argparse.Namespace):
    from . import denetim, esitle, geri, harita, kayit, kurulum, mcp, oturum, saglik, yedek
    from .depo import Depo

    if a.komut in ("kur", "kaldir"):
        k = kurulum.Kurulum(dene=a.dene)
        s = k.kur(a.kasa, a.uzak, a.istemci or kurulum.ISTEMCILER) if a.komut == "kur" else k.kaldir()
        return "\n".join((["Deneme: hiçbir şey değiştirilmedi."] if a.dene else []) + s["adimlar"] + ["", "Sana kalanlar:"] + [f"- {e}" for e in s["elle"]])
    if a.komut == "ara":
        return mcp.cagir(a.kasa, "ara", {"sorgu": " ".join(a.sorgu), "tur": a.tur, "gecersizler": a.gecersizler, "n": a.n,
                                         "yalniz_proje": a.yalniz_proje, "cwd": a.cwd or (os.getcwd() if a.yalniz_proje else None)})
    if a.komut in ("zaman", "gozden-gecir"):
        return mcp.cagir(a.kasa, a.komut.replace("-", "_"), {ad: getattr(a, ad, None) for ad in ("gun", "kimlik", "cwd", "n")})
    depo = Depo(a.kasa)
    match a.komut:
        case "baglam":
            return oturum.acilis(depo, oturum.Oturum.ac(depo, a.cwd, a.istemci))
        case "karar" | "ders":
            return kayit.yaz(depo, a.komut, a.baslik, a.gerekce, _virgullu(a.anahtar), proje=a.proje, yerini_aldigi=_virgullu(a.gecersiz_kilar), istemci="elle")
        case "bagla":
            return kayit.bagla(depo, a.kaynak, a.hedef, a.tur, a.neden)
        case "gecersiz":
            return kayit.gecersiz(depo, a.eski, a.yeni, a.neden)
        case "kapat":
            with sys.stdin if a.girdi == "-" else open(a.girdi, encoding="utf-8") as d:
                return mcp.cagir(a.kasa, "kapat", {**json.load(d), "kimlik": a.kimlik})
        case "esitle":
            s = esitle.esitle(depo, a.yon)
            if a.sessiz and s["durum"] not in ("tamam", "uzak-yok"):
                saglik.hata_yaz(depo, "eşitleme", s["mesaj"])
            return s
        case "oku":
            return mcp.oku(depo, a.kimlik)
        case "yedekle":
            if a.hepsi and (engel := esitle.yereli_kaydet(depo)):
                raise ValueError(engel)
            return yedek.yedekle(depo, a.yer)
        case "harita":
            yol = harita.ciz(depo, a.cikti)
            if a.ac:
                webbrowser.open(yol.as_uri())
            return f"Harita: {yol}"
        case "saglik":
            return saglik.olc(depo, kurulum.sorunlar(depo.kok))
        case "denetle":
            if a.dogrulanan:
                return denetim.dogrula(depo, _virgullu(a.dogrulanan))
            return denetim.denetle(depo, a.cwd, None if a.hepsi else oturum.projeyi_bul(depo, a.cwd)[0], a.n)
        case "geri-al":
            if a.commit:
                return geri.geri_al(depo, a.commit)
            return "\n".join(f"{y['commit']}  {y['zaman']}  {y['is']}" for y in geri.yazilanlar(depo)) or "Geri alınacak yazma yok."
        case "ozet":
            with depo.sira():
                degisen = depo.ozetle()
                depo.repo.kaydet(degisen, "sinaps: klasör özetleri")
            return {"yenilenen": degisen}


def ana(arguman: list[str] | None = None) -> int:
    for akis in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8", errors="replace")  # Windows konsolu
    a = _ayristirici().parse_args(arguman)
    if a.komut == "kanca":
        from .kanca import calistir

        try:
            girdi = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            girdi = {}
        yanit = calistir(a.olay, girdi if isinstance(girdi, dict) else {}, a.kasa or "", a.istemci)
        if yanit:
            print(yanit)
        return 0
    if a.komut != "kaldir" and not a.kasa:
        print("sinaps: --kasa ver ya da SINAPS_KASA değişkenini ayarla", file=sys.stderr)
        return 2
    if a.komut == "mcp":
        from .mcp import sun

        sun(a.kasa)
        return 0
    try:
        sonuc = _isle(a)
    except Exception as h:  # noqa: BLE001 — kullanıcıya yığın izi değil, ne yapacağı söylenir
        print(f"sinaps: {h}", file=sys.stderr)
        return 1
    print(sonuc if isinstance(sonuc, str) else json.dumps(sonuc, ensure_ascii=False, indent=2))
    return 1 if isinstance(sonuc, dict) and sonuc.get("durum") in ("hata", "cakisma", "engellendi") else 0
