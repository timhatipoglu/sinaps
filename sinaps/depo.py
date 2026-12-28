"""Kasa klasörü: güvenli yol, bölünmez yazma, sıra kilidi ve klasör özetleri.

Kurallar tek kapıdan geçer: motorun kasaya yazdığı her şey `Depo.yaz` içinden akar. Orada yol ve
içerik denetlenir, dosyalar yazılır, etkilenen özetler yenilenir ve hepsi tek commit olur.
"""

from __future__ import annotations

import contextlib
import os
import re
import time
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import ayar as ayarlar
from .belge import Belge
from .dil import kisalt
from .gizlilik import denetle
from .surum import Repo

YEREL = ".sinaps"  # makineye özel: indeks, oturum durumu, harita. Git'e girmez.
OZET = "INDEX.md"
_WINDOWS = os.name == "nt"
OZET_CIZGISI = "<!-- sinaps:liste (bu satırın altını motor üretir; üstünü sen yazabilirsin) -->"


class DepoHatasi(RuntimeError):
    pass


class YolYasak(DepoHatasi):
    pass


class Depo:
    def __init__(self, yer: str | os.PathLike):
        self.kok = Path(yer).expanduser().resolve()
        if not self.kok.is_dir():
            raise DepoHatasi(f"Kasa bulunamadı: {self.kok}")
        self.repo = Repo(self.kok)
        self._sirada = False
        self.ayari_yukle()

    # ------------------------------------------------------------ ayar ve yerler

    def ayari_yukle(self) -> None:
        ham = ayarlar.ham_oku(self.kok)
        self.ayar = ayarlar.ustune(ayarlar.varsayilan(), ham)
        self.salt_okunur = int(ham.get("sema") or ayarlar.SEMA) > ayarlar.SEMA

    def yeri(self, rol: str, *alt: str) -> str:
        return "/".join([self.ayar["roller"][rol], *alt])

    def simdi(self) -> datetime:
        with contextlib.suppress(Exception):  # Windows'ta saat dilimi verisi olmayabilir
            from zoneinfo import ZoneInfo

            if self.ayar["saatDilimi"]:
                return datetime.now(ZoneInfo(self.ayar["saatDilimi"]))
        return datetime.now().astimezone()

    def yerel(self, *alt: str) -> Path:
        """Makineye özel klasörde bir yol; klasörü yalnız kullanıcının okuyabileceği izinle açar."""
        hedef = self.kok.joinpath(YEREL, *alt)
        for klasor in (self.kok / YEREL, hedef.parent):
            klasor.mkdir(mode=0o700, parents=True, exist_ok=True)
        return hedef

    # ------------------------------------------------------------ okuma

    def var(self, yol: str) -> bool:
        return (self.kok / yol).is_file()

    def oku(self, yol: str) -> Belge:
        return Belge.coz((self.kok / yol).read_text(encoding="utf-8", errors="replace"))

    def gizli(self, yol: str) -> bool:
        """Aramaya, özete ve asistana hiç girmeyen yerler."""
        return _icinde(yol, self.ayar["yasak"]["aranmaz"])

    def belgeler(self):
        """Kasadaki her not için (göreli yol, dosya bilgisi). Sembolik bağlar izlenmez."""
        bekleyen = [""]
        while bekleyen:
            klasor = bekleyen.pop()
            with contextlib.suppress(OSError), os.scandir(self.kok / klasor) as girdiler:
                for g in girdiler:
                    yol = f"{klasor}/{g.name}" if klasor else g.name
                    if g.name[0] == "." or self.gizli(yol):
                        continue
                    if g.is_dir(follow_symlinks=False):
                        bekleyen.append(yol)
                    elif g.name.endswith(".md") and g.name != OZET and g.is_file(follow_symlinks=False):
                        yield yol, g.stat(follow_symlinks=False)

    # ------------------------------------------------------------ yazma

    def yol_denetle(self, yol: str) -> str:
        """Yazılacak yolu doğrular. Kasadan çıkan, kısayol üzerinden dolaşan ya da korunan yer reddedilir."""
        parcalar = PurePosixPath(str(yol).replace("\\", "/")).parts
        if not parcalar or parcalar[0] == "/" or ".." in parcalar or ":" in parcalar[0]:
            raise YolYasak(f"Kasanın dışına yazılamaz: {yol}")
        if parcalar[0] in (".git", YEREL):
            raise YolYasak(f"Motorun kendi klasörüne belge yazılamaz: {yol}")
        temiz = "/".join(parcalar)
        if _icinde(temiz, self.ayar["yasak"]["yazilamaz"]):
            raise YolYasak(f"Bu klasör sana ayrılmış, motor yazmaz: {temiz}")
        adim = self.kok
        for parca in parcalar:
            adim = adim / parca
            if adim.is_symlink():
                raise YolYasak(f"Yol bir kısayoldan (sembolik bağ) geçiyor: {temiz}")
        return temiz

    @contextlib.contextmanager
    def sira(self, bekle: float = 15.0):
        """Aynı anda tek yazar. Okuyup değiştiren iş, okumayı da bunun içinde yapar; iç içe çağrılabilir."""
        if self._sirada:
            yield
            return
        with kilitle(self.yerel("yazma.sira"), bekle) as alindi:
            if not alindi:
                raise DepoHatasi("Kasaya şu an başka bir oturum yazıyor; biraz sonra yeniden dene.")
            self._sirada = True
            try:
                yield
            finally:
                self._sirada = False

    def yaz(self, dosyalar: dict[str, str], ileti: str, *, yeni: tuple[str, ...] = ()) -> tuple[str | None, list[str]]:
        """Dosyaları tek commit'te yazar; (commit, uyarılar) döner.

        `yeni` içindeki yollar daha önce var olmamalıdır. Denetimlerden biri takılırsa hiçbir dosyaya dokunulmaz.
        """
        if self.salt_okunur:
            raise DepoHatasi("Kasa daha yeni bir Sinaps sürümüyle yazılmış; bu sürüm yalnız okuyabilir.")
        hazir, uyarilar = {}, []
        for yol, metin in dosyalar.items():
            temiz = self.yol_denetle(yol)
            uyarilar += denetle(metin, self.ayar["kisiselVeri"])
            hazir[temiz] = metin.rstrip("\n") + "\n"
        with self.sira():
            for temiz in map(self.yol_denetle, yeni):
                if (self.kok / temiz).exists():
                    raise DepoHatasi(f"Bu adda bir belge zaten var: {temiz}")
            for yol, metin in hazir.items():
                degistir(self.kok / yol, metin)
            ozetler = self.ozetle({str(PurePosixPath(y).parent) for y in hazir})
            sha = self.repo.kaydet([*hazir, *ozetler], ileti)
        return sha, list(dict.fromkeys(uyarilar))

    # ------------------------------------------------------------ klasör özetleri

    def ozetle(self, klasorler: set[str] | None = None) -> list[str]:
        """Klasörlerin (ve üstlerinin) INDEX.md listesini yeniler, değişenleri döner. None: bütün kasa.

        Satırlar indeksten gelir; klasördeki dosyalar tek tek açılmaz, büyük kasada da hızlıdır.
        """
        from .indeks import Indeks

        satirlar: dict[str, dict[str, str]] = {}
        with Indeks(self) as ind:
            for k in ind.hepsi():
                klasor, _, ad = k["yol"].rpartition("/")
                gecersiz = " · ~~geçersiz~~" if k["durum"] == "gecersiz" else ""
                satirlar.setdefault(klasor, {})[ad] = (
                    f"- [[{ad[:-3]}]] — {kisalt(k['baslik'], 90)}{gecersiz}" + (f" · {kisalt(k['ozet'], 110)}" if k["ozet"] else "")
                )
        if klasorler is None:
            klasorler = {""}
            for yer, altlar, _ in os.walk(self.kok):
                g = Path(yer).relative_to(self.kok).as_posix()
                altlar[:] = [a for a in altlar if a[0] != "." and not self.gizli(f"{g}/{a}".removeprefix("./"))]
                klasorler.add("" if g == "." else g)
        hepsi = {ust for k in klasorler for ust in _ustler("" if k == "." else k)}
        degisen = []
        for klasor in sorted(hepsi, key=len, reverse=True):
            yer = self.kok / klasor
            if self.gizli(klasor) or not yer.is_dir():
                continue
            liste = dict(satirlar.get(klasor, {}))
            for alt in os.scandir(yer):
                if alt.name[0] != "." and alt.is_dir(follow_symlinks=False):
                    sayi = sum(1 for a in os.listdir(alt.path) if a[0] != "." and a != OZET)
                    liste[alt.name] = f"- [[{alt.name}/{OZET[:-3]}|{alt.name}/]] ({sayi} öğe)"
            tarihli = _icinde(klasor, [self.yeri("oturumlar")])
            govde = "\n".join(liste[a] for a in sorted(liste, reverse=tarihli)) or "_Boş._"
            yol = f"{klasor}/{OZET}".lstrip("/")
            eski = (self.kok / yol).read_text(encoding="utf-8") if self.var(yol) else None
            bas = (eski if eski is not None else _ozet_basi(klasor)).partition(OZET_CIZGISI)[0].rstrip()
            metin = f"{bas}\n\n{OZET_CIZGISI}\n\n{govde}\n"
            if metin != eski:
                degistir(self.kok / yol, metin)
                degisen.append(yol)
        return degisen


@contextlib.contextmanager
def kilitle(dosya: Path, bekle: float):
    """İşletim sistemi kilidi; alınıp alınmadığını verir. Tutan süreç ölürse kilit kendiliğinden düşer, dosya kalır."""
    fd = os.open(dosya, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        son, alindi = time.monotonic() + bekle, False
        while not alindi:
            try:
                if _WINDOWS:
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                alindi = True
            except (BlockingIOError, PermissionError):
                if time.monotonic() > son:
                    break
                time.sleep(0.05)
        yield alindi
    finally:
        os.close(fd)  # kilidi de bırakır


def degistir(hedef: Path, metin: str, izin: int | None = None) -> None:
    """Dosyayı bölünmeden değiştirir: okuyan ya eskisini ya yenisini görür."""
    hedef.parent.mkdir(parents=True, exist_ok=True)
    ara = hedef.parent / f".{hedef.name}.{os.getpid()}.{time.monotonic_ns()}"
    try:
        with open(ara, "x", encoding="utf-8", newline="\n") as d:
            d.write(metin)
        if izin is not None:
            os.chmod(ara, izin)
        for kalan in range(8, -1, -1):
            try:
                os.replace(ara, hedef)
                break
            except PermissionError:  # Windows'ta virüs tarayıcı ya da Obsidian dosyayı kısa süre tutabilir
                if not _WINDOWS or not kalan:
                    raise
                time.sleep(0.04)
    finally:
        ara.unlink(missing_ok=True)


def _icinde(yol: str, klasorler: list[str]) -> bool:
    return any(re.fullmatch(re.escape(k.strip("/")) + r"(/.*)?", yol) for k in klasorler)


def _ustler(klasor: str) -> list[str]:
    parcalar = klasor.split("/") if klasor else []
    return ["/".join(parcalar[:i]) for i in range(len(parcalar) + 1)]


def _ozet_basi(klasor: str) -> str:
    ad = klasor.rsplit("/", 1)[-1] or "Kasa haritası"
    return Belge({"title": ad, "type": "index", "author": "sinaps"}, f"# {ad}").metin()
