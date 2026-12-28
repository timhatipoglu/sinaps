"""Arama indeksi: her sözcüğün hangi kayıtta geçtiğini tutan yerel SQLite dosyası.

Asıl kaynak Markdown'dır; indeks silinirse kendini yeniden kurar. Arama yalnız sorgudaki sözcüklerin
satırlarını okur, bu yüzden kasa büyüdükçe belirgin yavaşlamaz.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import PurePosixPath

from .belge import Belge
from .depo import Depo
from .dil import katla, kisalt, kok, sozcukler, tek_satir

BICIM = 5
DOSYA = f"indeks-{BICIM}.db"  # güncellemeden sonra açık kalan eski sürüm kendi dosyasını kullanır, ikisi birbirini bozmaz
BASLIK_AGIRLIGI = 3
DOYUM, BOY_ETKISI = 1.4, 0.6  # BM25
KAYIT_TURLERI = ("karar", "ders")

_KURULUM = """
CREATE TABLE kayit(no INTEGER PRIMARY KEY, yol TEXT UNIQUE, mt INTEGER, boy INTEGER, kimlik TEXT, tur TEXT, durum TEXT,
  proje TEXT, tarih TEXT, an TEXT, guncel TEXT, baslik TEXT, ozet TEXT, yerine TEXT, anahtar TEXT, uzunluk INTEGER);
CREATE INDEX kayit_kimlik ON kayit(kimlik);
CREATE TABLE gecis(sozcuk TEXT, no INTEGER, siklik INTEGER, PRIMARY KEY(sozcuk, no)) WITHOUT ROWID;
CREATE INDEX gecis_no ON gecis(no);
CREATE TABLE bag(no INTEGER, hedef TEXT, tur TEXT, neden TEXT);
CREATE INDEX bag_no ON bag(no);
CREATE INDEX bag_hedef ON bag(hedef);
"""


class Indeks:
    """`with Indeks(depo) as ind:` — açılırken değişen dosyaları tazeler."""

    def __init__(self, depo: Depo):
        self.depo = depo

    def __enter__(self) -> "Indeks":
        dosya = self.depo.yerel(DOSYA)
        try:
            self._ac(dosya)
        except sqlite3.DatabaseError as h:
            if "locked" in str(h):
                raise
            dosya.unlink(missing_ok=True)  # bozuk indeks: kaynağı Markdown, yeniden kurulur
            self._ac(dosya)
        return self

    def __exit__(self, *_) -> None:
        self.vt.close()

    def _ac(self, dosya) -> None:
        self.vt = sqlite3.connect(dosya, timeout=10, isolation_level=None)
        self.vt.row_factory = sqlite3.Row
        try:
            if self.vt.execute("PRAGMA user_version").fetchone()[0] != BICIM:
                self._kur(dosya)
            self._tazele()
        except BaseException:
            self.vt.close()
            raise

    def _kur(self, dosya) -> None:
        self.vt.execute("BEGIN IMMEDIATE")
        if self.vt.execute("PRAGMA user_version").fetchone()[0] != BICIM:  # beklerken başkası kurmuş olabilir
            for (ad,) in self.vt.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                self.vt.execute(f'DROP TABLE "{ad}"')
            for komut in _KURULUM.split(";"):
                self.vt.execute(komut)
            self.vt.execute(f"PRAGMA user_version={BICIM}")
        self.vt.execute("COMMIT")
        os.chmod(dosya, 0o600)

    def _tazele(self) -> None:
        bilinen = {y: (mt, boy) for y, mt, boy in self.vt.execute("SELECT yol, mt, boy FROM kayit")}
        diskteki = {y: (d.st_mtime_ns, d.st_size) for y, d in self.depo.belgeler()}
        eskiyen = [y for y in bilinen if y not in diskteki]
        yenilenen = [y for y, imza in diskteki.items() if bilinen.get(y) != imza]
        if not eskiyen and not yenilenen:
            return
        self.vt.execute("BEGIN IMMEDIATE")
        try:
            for yol in eskiyen + [y for y in yenilenen if y in bilinen]:
                self._cikar(yol)
            for yol in yenilenen:
                self._ekle(yol, *diskteki[yol])
            self.vt.execute("COMMIT")
        except BaseException:
            self.vt.execute("ROLLBACK")
            raise

    def _cikar(self, yol: str) -> None:
        for (no,) in self.vt.execute("SELECT no FROM kayit WHERE yol=?", (yol,)).fetchall():
            for tablo in ("gecis", "bag", "kayit"):
                self.vt.execute(f"DELETE FROM {tablo} WHERE no=?", (no,))

    def _ekle(self, yol: str, mt: int, boy: int) -> None:
        try:
            b = self.depo.oku(yol)
        except OSError:
            return
        self._cikar(yol)  # aynı anda başka süreç eklemiş olabilir
        kimlik = PurePosixPath(yol).stem
        baslik = tek_satir(b.ust.get("title") or kimlik)
        anahtar = b.ust.get("anahtar") or []
        anahtar = [str(a) for a in anahtar] if isinstance(anahtar, list) else [str(anahtar)]
        tur = "index" if yol in (self.depo.yeri("kurallar"), "CLAUDE.md", "AGENTS.md") else str(b.ust.get("type") or "not")
        siklik: dict[str, int] = {}
        for metin, agirlik in ((baslik, BASLIK_AGIRLIGI), (" ".join(anahtar), BASLIK_AGIRLIGI), (_aranacak(b), 1)):
            for s in sozcukler(metin):
                for bicim, _ in _yazimlar(s):
                    siklik[bicim] = siklik.get(bicim, 0) + agirlik
        ozet = tek_satir(b.bolum("Neden", "Bağlam", "Durum", "Ne yapıldı")) or tek_satir(b.ust.get("ozet") or "") or b.ilk_cumle()
        no = self.vt.execute(
            "INSERT INTO kayit(yol,mt,boy,kimlik,tur,durum,proje,tarih,an,guncel,baslik,ozet,yerine,anahtar,uzunluk) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (yol, mt, boy, kimlik, tur, str(b.ust.get("durum") or ""), b.ust.get("proje"),
             str(b.ust.get("created") or ""), _utc(b.ust.get("an")), str(b.ust.get("updated") or b.ust.get("created") or ""), baslik, kisalt(ozet, 260), b.ust.get("yerine"), json.dumps(anahtar, ensure_ascii=False),
             max(1, sum(f for s, f in siklik.items() if s[0] not in "=~"))),
        ).lastrowid
        self.vt.executemany("INSERT INTO gecis VALUES(?,?,?)", [(s, no, f) for s, f in siklik.items()])
        nedenli = b.baglar()
        diger = set(b.baglantilar()) - {h for _, h, _ in nedenli} - {kimlik}
        self.vt.executemany("INSERT INTO bag VALUES(?,?,?,?)", [(no, h, t, n) for t, h, n in nedenli] + [(no, h, "gecer", "") for h in sorted(diger)])

    # ------------------------------------------------------------ sorular

    def hepsi(self, tur: str | None = None, *, proje: str | None = "*", gecerli: bool = False) -> list[dict]:
        """Kayıtlar, yeniden eskiye. proje="*" hepsi, None projesiz (genel) olanlar."""
        kosul, deger = ["1"], []
        if tur:
            kosul.append("tur=?")
            deger.append(tur)
        if proje != "*":
            kosul.append("proje IS ?")
            deger.append(proje)
        if gecerli:
            kosul.append("durum<>'gecersiz'")
        sorgu = f"SELECT * FROM kayit WHERE {' AND '.join(kosul)} ORDER BY tarih DESC, an DESC, kimlik DESC"
        return [dict(s) for s in self.vt.execute(sorgu, deger)]

    def bul(self, kimlik: str) -> dict | None:
        """Kimlik, dosya yolu ya da [[bağlantı]] yazımıyla tek kayıt. Belirsizse None.

        Yol verildiyse yalnız o dosya aranır; aynı adlı başka projenin dosyası yerine geçmez.
        """
        ad = kimlik.strip().strip("[]").split("|")[0].replace("\\", "/").removesuffix(".md")
        ad = ad.removeprefix(self.depo.kok.as_posix() + "/").removeprefix("./")
        s = self.vt.execute("SELECT * FROM kayit WHERE yol=?", (ad + ".md",)).fetchall()
        if not s and "/" not in ad:
            s = self.vt.execute("SELECT * FROM kayit WHERE kimlik=? LIMIT 2", (ad,)).fetchall()
        return dict(s[0]) if len(s) == 1 else None

    def ara(self, sorgu: str, n: int = 6, *, turler: tuple[str, ...] = (), proje: str | None = None, yalniz: bool = False, gecersizler: bool = False) -> list[dict]:
        """Sorguya en uygun kayıtlar. `proje` onun kayıtlarını öne alır; `yalniz` ise öteki projelerinkini hiç getirmez, genel kayıtlar kalır.

        `kapsam`: sorgudaki bilginin ne kadarının tuttuğu (0–1, seyrek sözcük daha çok sayılır).
        `tutan`: eşleşen ayrı sözcük sayısı; `baslikta`: bunların başlıkta ya da anahtarda geçenleri. Üçü, zayıf sonucu göstermemek için kullanılır.
        """
        istenen = list(dict.fromkeys(sozcukler(sorgu)))
        if not istenen:
            return []
        kosul, deger = ["tur<>'index'"], []  # kural belgeleri bilgi kaydı değildir
        if turler:
            kosul.append(f"tur IN ({','.join('?' * len(turler))})")
            deger += turler
        if yalniz:
            kosul.append("(proje IS NULL OR proje=?)")
            deger.append(proje)
        if not gecersizler:
            kosul.append("durum<>'gecersiz'")
        kosul = " AND ".join(kosul)
        adet, boy = self.vt.execute(f"SELECT count(*), avg(uzunluk) FROM kayit WHERE {kosul}", deger).fetchone()
        if not adet:
            return []

        puan: dict[int, float] = {}
        tutan: dict[int, dict[str, float]] = {}
        baslikta: dict[int, set[str]] = {}
        toplam = 0.0
        for s in istenen:
            en_cok = 0.0
            for bicim, agirlik in self._bicimler(s):
                satirlar = self.vt.execute(
                    f"SELECT g.no, g.siklik, k.uzunluk FROM gecis g JOIN kayit k ON k.no=g.no WHERE g.sozcuk=? AND {kosul}", (bicim, *deger)
                ).fetchall()
                if not satirlar:
                    continue
                deger_ = math.log(1 + (adet - len(satirlar) + 0.5) / (len(satirlar) + 0.5))
                en_cok = max(en_cok, deger_ + 0.5)
                for no, siklik, uzunluk in satirlar:
                    doymus = siklik * (DOYUM + 1) / (siklik + DOYUM * (1 - BOY_ETKISI + BOY_ETKISI * uzunluk / boy))
                    puan[no] = puan.get(no, 0) + agirlik * deger_ * doymus
                    if siklik >= BASLIK_AGIRLIGI:
                        baslikta.setdefault(no, set()).add(s)
                    tutan.setdefault(no, {})[s] = max(tutan[no].get(s, 0) if no in tutan else 0, (deger_ + 0.5) * min(1.0, agirlik * 2))
            toplam += en_cok or 0.5 + math.log(1 + adet)  # kasada hiç geçmeyen sözcük de sorgunun parçasıdır
        if not puan:
            return []
        sonuc = []
        nolar = list(puan)
        for i in range(0, len(nolar), 500):
            dilim = nolar[i : i + 500]
            for k in self.vt.execute(f"SELECT * FROM kayit WHERE no IN ({','.join('?' * len(dilim))})", dilim):
                kapsam = min(1.0, sum(tutan[k["no"]].values()) / toplam)
                p = puan[k["no"]] * (0.5 + kapsam / 2)
                p *= 0.6 if k["tur"] == "oturum" else 1  # günlük, damıtılmış kayıttan az güvenilirdir
                p *= 0.3 if k["durum"] == "gecersiz" else 1
                p *= 1.25 if proje and k["proje"] == proje else 1
                sonuc.append({**dict(k), "puan": p, "kapsam": kapsam, "tutan": len(tutan[k["no"]]), "baslikta": len(baslikta.get(k["no"], ()))})
        sonuc.sort(key=lambda k: (-k["puan"], k["yol"]))
        return sonuc[:n]

    def _bicimler(self, sozcuk: str) -> list[tuple[str, float]]:
        """Sözcüğün indekste aranacak yazımları ve ağırlıkları."""
        k = kok(sozcuk)
        bicimler = _yazimlar(sozcuk)
        if len(k) < 4 or self.vt.execute("SELECT 1 FROM gecis WHERE sozcuk IN (?,?) LIMIT 1", (k, "~" + k[:4])).fetchone():
            return bicimler
        # Hiç geçmiyorsa yazım hatası ya da ünlü düşmesi olabilir: aynı başlayan en yakın kök.
        adaylar = self.vt.execute("SELECT DISTINCT sozcuk FROM gecis WHERE sozcuk>=? AND sozcuk<?", (k[:3], k[:3] + "\U0010ffff"))
        yakin = min((( _uzaklik(k, a), a) for (a,) in adaylar), default=(9, ""))
        return [(yakin[1], 0.6)] if yakin[0] <= 1 and len(yakin[1]) >= 4 else bicimler

    def onerilenler(self, kayit: dict, n: int = 5) -> list[tuple[dict, list[str]]]:
        """Bağlanmamış olsa da aynı konuyu işleyen kayıtlar ve ortak sözcükleri. Öneridir; bağ sayılmaz."""
        konu = konusu(kayit)
        sonuc = []
        for b in self.ara(konu, n, turler=KAYIT_TURLERI):
            if b["kimlik"] != kayit["kimlik"] and b["tutan"] >= 3 and b["kapsam"] >= 0.25:
                kokler = {kok(s) for s in sozcukler(konusu(b))}
                sonuc.append((b, [s for s in dict.fromkeys(sozcukler(konu)) if kok(s) in kokler]))
        return sonuc

    def komsular(self, kayit: dict, *, gunluk: bool = False) -> list[dict]:
        """Kayda bağlı kararlar ve dersler, güçlüden zayıfa; her birinde `iliski` ve `aciklama`.

        Geçersiz komşunun yerine onun yerini alan kayıt gelir. `gunluk`: aynı oturumda yazılanlar da eklenir.
        """
        bulunan: dict[str, dict] = {}

        def ekle(hedef: str, iliski: str, aciklama: str) -> None:
            k = self.bul(hedef)
            for _ in range(5):  # zincir: eski → yenisi → onun yenisi
                if not k or k["durum"] != "gecersiz":
                    break
                k = self.bul(k["yerine"]) if k["yerine"] else None
            if k and k["tur"] in (*KAYIT_TURLERI, "not") and k["kimlik"] != kayit["kimlik"]:
                bulunan.setdefault(k["kimlik"], {**k, "iliski": iliski, "aciklama": aciklama})

        giden = "SELECT hedef, tur, neden FROM bag WHERE no=?"
        gelen = "SELECT k.kimlik, b.tur, b.neden, k.tur FROM bag b JOIN kayit k ON k.no=b.no WHERE b.hedef=?"
        satirlar = [(h, t, n) for h, t, n in self.vt.execute(giden, (kayit["no"],)).fetchall()]
        gelenler = self.vt.execute(gelen, (kayit["kimlik"],)).fetchall()
        satirlar += [(h, t, n) for h, t, n, tur in gelenler if tur != "oturum"]
        for hedef, tur, neden in sorted(satirlar, key=lambda s: s[1] == "gecer"):
            ekle(hedef, tur, neden)
        if gunluk:
            for oturum, _, _, tur in gelenler:
                if tur == "oturum":
                    for (h,) in self.vt.execute("SELECT b.hedef FROM bag b JOIN kayit k ON k.no=b.no WHERE k.kimlik=?", (oturum,)).fetchall():
                        ekle(h, "oturum", "aynı oturumda yazıldı")
        return list(bulunan.values())


def _utc(an) -> str:
    """Saat dilimi farklı bilgisayarların yazdıkları da doğru sıralansın. Saati olmayan eski kayıtta boş."""
    try:
        return datetime.fromisoformat(str(an)).astimezone(timezone.utc).isoformat(timespec="microseconds")
    except ValueError:
        return ""


def konusu(kayit: dict) -> str:
    return f"{kayit['baslik']} {' '.join(json.loads(kayit['anahtar']))}"


def _yazimlar(sozcuk: str) -> list[tuple[str, float]]:
    """Sözcüğün indeksteki yazımları ve ağırlıkları.

    Kök çekimleri birleştirir; "=" birebir yazımı öne alır; "~" kısa kökleri yakalar ("yazı", "yazısı").
    """
    yazimlar = [(kok(sozcuk), 1.0)]
    if len(sozcuk) > 5:
        yazimlar.append(("=" + sozcuk, 0.5))
    if len(sozcuk) >= 4:
        yazimlar.append(("~" + sozcuk[:4], 0.4))
    return yazimlar


def _aranacak(b: Belge) -> str:
    """Bağ listesi başka kayıtların kimliklerini taşır; aramayı bulandırmasın diye dışarıda kalır."""
    return "\n".join(f"{ad}\n{icerik}" for ad, icerik in b.bolumler() if katla(ad) not in ("baglar", "degisen dosyalar", "yerini aldigi"))


def _uzaklik(a: str, b: str) -> int:
    """İki yazım arasındaki en az düzeltme sayısı; yan yana harf yer değiştirmesi tek düzeltmedir."""
    onceki2, onceki = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        satir = [i]
        for j, y in enumerate(b, 1):
            en_az = min(onceki[j] + 1, satir[-1] + 1, onceki[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                en_az = min(en_az, onceki2[j - 2] + 1)
            satir.append(en_az)
        onceki2, onceki = onceki, satir
    return onceki[-1]
