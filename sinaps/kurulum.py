"""Kasayı hazırlar, asistanları bağlar ve istenirse geri alır.

Yapılacak iş önce bir listeye dizilir; `dene` ile yalnız liste gösterilir. Kullanıcının var olan
dosyaları değiştirilmez, istemci ayarları birleştirilir ve ilk değişiklikten önce yedeklenir.
"""

from __future__ import annotations

import contextlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import ayar as ayarlar
from .depo import Depo, degistir
from .surum import Repo, adressiz

YEDEK = ".sinaps-yedek"
BETIK = Path(__file__).resolve().parents[1] / "sinaps.py"
ISTEMCILER = ("claude", "codex", "cursor", "antigravity")
# Kancası olmayan, sunucuyu bir JSON dosyasından okuyan istemciler: (biri varsa kurulu sayılan klasörler, ayar dosyası)
JSON_ISTEMCILER = {"cursor": ((".cursor",), ".cursor/mcp.json"),
                   "antigravity": ((".gemini/config", ".gemini/antigravity"), ".gemini/config/mcp_config.json")}
# İstemcinin olayı → (sinaps olayı, saniye olarak süre sınırı)
KANCALAR = {"SessionStart": ("oturum-basi", 20), "UserPromptSubmit": ("mesaj", 10), "Stop": ("dur", 10),
            "PreCompact": ("sikisma", 20), "SessionEnd": ("oturum-sonu", 20)}

KURALLAR = """---
title: Sinaps kuralları
type: index
author: sinaps
---

# Hafıza nasıl işler

Buradaki her belge düz Markdown'dır. Kararlar, dersler ve oturumlar birbirine nedenleriyle bağlanır; bağları Obsidian'da
ya da `sinaps harita` ile görebilirsin.

## Asistana

- Açılış paketi gelmediyse önce `baglam`.
- Eski bir kararı hatırlaman gerekiyorsa `ara`; tahminle ilerleme.
- Karar alındığında nedenini de yaz. Eskisinin yerine geçiyorsa `gecersiz_kilar` ver.
- İki kayıt birlikte okunmalıysa `bagla` ve nedenini söyle. Sırf aynı konudalar diye bağlama.
- İşin sonunda `kapat`.
- Yanlış yazdığını `geri_al`. Kullanıcı hafızayı denetlemeni isterse `denetle`; bulguyu okumadan kayıt değiştirme.
- Parola, anahtar ve kişisel veri yazma; motor zaten çoğunu geri çevirir.
- Karar, ders ve oturum dosyalarını araçlarla değiştir. `kisisel/` klasörü kullanıcınındır.

## Yerleşim

- `projeler/<ad>/` — projenin durumu (`DURUM.md`), kararları ve dersleri
- `kararlar/`, `notlar/dersler/` — bütün projelerde geçerli olanlar
- `notlar/` — kalıcı bilgi
- `oturumlar/` — hangi gün ne yapıldı
- `hafiza.md` — kısa ve geçici notlar
- `kisisel/` — motorun ne okuduğu ne yazdığı yer
- `INDEX.md` — klasörün içindekiler; motor yeniler
"""
_YONLENDIR = "# Kurallar\n\nBu klasörde çalışmadan önce [SINAPS.md](SINAPS.md) belgesini oku.\n"
SABLON = {
    "SINAPS.md": KURALLAR,
    "CLAUDE.md": _YONLENDIR,
    "AGENTS.md": _YONLENDIR,
    "hafiza.md": "---\ntitle: Geçici notlar\ntype: hafiza\n---\n\n# Geçici notlar\n\nBirkaç gün geçerli olan şeyler. Kalıcıysa karar ya da ders yap.\n\n## Bekleyen\n",
    "notlar/hakkimda.md": "---\ntitle: Hakkımda\ntype: not\n---\n\n# Hakkımda\n\nBütün asistanların bilmesini istediğin şeyleri buraya yaz: işin, araçların, tercihlerin.\n",
    "kisisel/BENIOKU.md": "Bu klasör yalnız senin. Motor buradakileri okumaz, aramaya katmaz, asistana vermez.\n",
    ".gitignore": ".sinaps/\nkisisel/*\n!kisisel/BENIOKU.md\n.obsidian/workspace*\n.trash/\n.DS_Store\nThumbs.db\n",
    ".gitattributes": "*.md text eol=lf\n",
}
KLASORLER = ("projeler", "kararlar", "notlar/dersler", "oturumlar")


def _yazim(komut: list[str]) -> str:
    """Komutun, kullanıcının kendi kabuğuna yapıştırabileceği yazımı."""
    return subprocess.list2cmdline(komut) if sys.platform == "win32" else shlex.join(komut)


def _dis_komut(komut: list[str]) -> str:
    """Boş dize: başarılı. Yoksa hata metni."""
    try:
        s = subprocess.run(
            [shutil.which(komut[0]) or komut[0], *komut[1:]],  # Windows'ta komut bir .cmd dosyası olabilir
            capture_output=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as h:
        return str(h)
    return "" if s.returncode == 0 else (s.stderr or s.stdout or "bilinmeyen hata").strip()[:240]


class Kurulum:
    def __init__(self, ev: Path | None = None, *, dene: bool = False, python: str | None = None, dis_komut=_dis_komut, bul=shutil.which):
        self.ev, self.dene = ev or Path.home(), dene
        self.python, self.dis_komut, self.bul = python or sys.executable, dis_komut, bul
        self.adimlar: list[str] = []
        self.elle: list[str] = []

    def yap(self, aciklama: str, is_, *girdi) -> None:
        self.adimlar.append(aciklama)
        if not self.dene:
            is_(*girdi)

    def rapor(self) -> dict:
        return {"dene": self.dene, "adimlar": self.adimlar, "elle": self.elle}

    # ------------------------------------------------------------ kur

    def kur(self, kasa: str, uzak: str | None = None, istemciler=ISTEMCILER) -> dict:
        if uzak and (uzak.startswith("-") or "::" in uzak):
            raise ValueError("Uzak adres geçersiz.")
        yer = Path(kasa).expanduser().resolve()
        if uzak and not (yer.is_dir() and any(yer.iterdir())):
            self.yap(f"Kasa: {yer} (uzak depodaki kayıtlar indirilir)", self._indir, yer, uzak)
        else:
            self.yap(f"Kasa: {yer}", lambda: yer.mkdir(mode=0o700, parents=True, exist_ok=True))
        eklenen = []
        ayar = {"sema": ayarlar.SEMA, "repolar": {}, "esitleme": bool(uzak)}
        for yol, metin in {**SABLON, ayarlar.DOSYA: ayarlar.ham_metin(ayar)}.items():
            if self.dene and not yer.exists() and uzak:
                break  # ne eksik olduğu ancak indirince bilinir
            if not (yer / yol).exists():
                self.yap(f"  yeni: {yol}", degistir, yer / yol, metin)
                eklenen.append(yol)
        for k in KLASORLER:
            if not (yer / k).exists():
                self.yap(f"  yeni: {k}/", lambda k=k: (yer / k).mkdir(parents=True))
        if uzak and ayarlar.DOSYA not in eklenen:
            self.yap("  eşitleme açılır", self._esitleme_ac, yer)
            eklenen.append(ayarlar.DOSYA)
        self.yap("Git: yalnız yukarıdaki dosyalar kaydedilir, kendi notların olduğu gibi kalır", self._git, yer, eklenen, uzak)
        for ad in istemciler:
            if ad in JSON_ISTEMCILER:
                self._json_istemci(ad, yer)
            else:
                getattr(self, f"_{ad}")(yer)
        self.elle.append("MCP destekleyen başka bir araç için sunucu komutu: " + _yazim(self._sunucu(yer)))
        self.elle.append("Açık asistanları kapatıp yeniden aç.")
        return self.rapor()

    @staticmethod
    def _indir(yer: Path, uzak: str) -> None:
        """İkinci bilgisayar boş bir kasayla başlamaz: var olan kasanın geçmişini sürdürür."""
        yer.parent.mkdir(parents=True, exist_ok=True)
        kod, cikti = Repo(yer.parent).dene("clone", "--quiet", "--", uzak, str(yer), sure=600)
        if kod:
            raise ValueError(f"Uzak kasa indirilemedi, hiçbir ayar değiştirilmedi: {adressiz(cikti)[:240]}")
        with contextlib.suppress(OSError):
            yer.chmod(0o700)
        r = Repo(yer)
        if not r.bas():
            r.yap("symbolic-ref", "HEAD", "refs/heads/main")  # uzak depo yeni açılmış ve boş

    @staticmethod
    def _esitleme_ac(yer: Path) -> None:
        degistir(yer / ayarlar.DOSYA, ayarlar.ham_metin({**ayarlar.ham_oku(yer), "esitleme": True}))

    def _git(self, yer: Path, eklenen: list[str], uzak: str | None) -> None:
        r = Repo(yer)
        if not (yer / ".git").exists():
            r.yap("init", "--quiet", "--initial-branch=main")
        r.kaydet([*eklenen, *Depo(yer).ozetle()], "sinaps: kurulum")
        eski = r.sor("remote", "get-url", "origin")
        if uzak and not eski:
            r.yap("remote", "add", "origin", uzak)
        elif uzak and eski != uzak:
            self.elle.append(f"Kasanın uzak adresi zaten var, değiştirilmedi. İstersen: {_yazim(['git', '-C', str(yer), 'remote', 'set-url', 'origin', uzak])}")

    # ------------------------------------------------------------ istemciler

    def _sunucu(self, yer: Path) -> list[str]:
        return [self.python, str(BETIK), "mcp", "--kasa", str(yer)]

    def _mcp_kaydi(self, arac: str, yer: Path, *kapsam: str) -> None:
        komut = [arac, "mcp", "add", "sinaps", *kapsam, "--", *self._sunucu(yer)]
        if not self.bul(arac):
            self.elle.append(f"`{arac}` bulunamadı. Kurduktan sonra: {_yazim(komut)}")
            return

        def kaydet():
            self.dis_komut([arac, "mcp", "remove", "sinaps", *kapsam])  # eski kayıt yoksa hata vermesi önemsiz
            hata = self.dis_komut(komut)
            if hata:
                self.elle.append(f"{arac} bağlanamadı ({hata}). Elle: {_yazim(komut)}")

        self.yap(f"{arac}: hafıza araçları", kaydet)

    def _kancalar(self, dosya: Path, yer: Path, istemci: str) -> None:
        def ekle(v: dict) -> dict:
            v = kancalari_cikar(v)
            for olay, (ad, sure) in KANCALAR.items():
                komut = f"{_tirnakla(self.python)} {_tirnakla(BETIK)} kanca {ad} --kasa {_tirnakla(yer)} --istemci {istemci}"
                v.setdefault("hooks", {}).setdefault(olay, []).append({"hooks": [{"type": "command", "command": komut, "timeout": sure}]})
            return v

        self.yap(f"{istemci}: kancalar → {dosya}", _json_degistir, dosya, ekle)

    def _claude(self, yer: Path) -> None:
        self._mcp_kaydi("claude", yer, "-s", "user")
        self._kancalar(self.ev / ".claude" / "settings.json", yer, "claude-code")

    def _codex(self, yer: Path) -> None:
        self._mcp_kaydi("codex", yer)
        if self.bul("codex"):
            self._kancalar(self.ev / ".codex" / "hooks.json", yer, "codex")
            self.elle.append("Codex'te `/hooks` yazıp yeni kancalara izin ver.")

    def _json_istemci(self, ad: str, yer: Path) -> None:
        komut, *arg = self._sunucu(yer)
        for dosya in _json_dosyalari(self.ev, ad):
            self.yap(f"{ad}: hafıza araçları (kanca desteği yok, asistan `baglam`ı kendi çağırır)", _json_degistir, dosya,
                     lambda v: {**v, "mcpServers": {**v.get("mcpServers", {}), "sinaps": {"command": komut, "args": arg}}})

    # ------------------------------------------------------------ kaldır

    def kaldir(self) -> dict:
        for dosya in (self.ev / ".claude" / "settings.json", self.ev / ".codex" / "hooks.json"):
            if dosya.exists():
                self.yap(f"kancalar çıkarılır: {dosya}", _json_degistir, dosya, kancalari_cikar)
        for dosya in (d for ad in JSON_ISTEMCILER for d in _json_dosyalari(self.ev, ad)):
            if dosya.exists():
                self.yap(f"sunucu çıkarılır: {dosya}", _json_degistir, dosya,
                         lambda v: {**v, "mcpServers": {a: s for a, s in v.get("mcpServers", {}).items() if a != "sinaps"}})
        for arac, *kapsam in (("claude", "-s", "user"), ("codex",)):
            if self.bul(arac):
                self.yap(f"{arac}: hafıza araçları çıkarılır", self.dis_komut, [arac, "mcp", "remove", "sinaps", *kapsam])
        self.elle.append("Kasana dokunulmadı.")
        return self.rapor()


def sorunlar(kasa: Path, ev: Path | None = None) -> list[str]:
    """Kurulu asistanların bağlantısında eksik olanlar. Sessizce kopan bağlantı, hafızanın yazılmadığını günler sonra fark ettirir."""
    ev, bulunan = ev or Path.home(), []
    for ad, dosya in (("claude", ev / ".claude" / "settings.json"), ("codex", ev / ".codex" / "hooks.json")):
        if not dosya.parent.is_dir():
            continue
        try:
            kancalar = json.loads(dosya.read_text(encoding="utf-8")).get("hooks", {})
        except FileNotFoundError:
            kancalar = {}
        except (OSError, ValueError, AttributeError) as h:
            bulunan.append(f"{ad}: {dosya} okunamadı ({h}).")
            continue
        komutlar = {olay: [h.get("command", "") for g in gruplar for h in g.get("hooks", []) if _bizim(h)] for olay, gruplar in kancalar.items()}
        eksik = [olay for olay in KANCALAR if not komutlar.get(olay)]
        if eksik:
            bulunan.append(f"{ad}: kanca eksik ({', '.join(eksik)}); `kur` komutunu yeniden çalıştır.")
        parcalar = {p for olay in komutlar.values() for k in olay for p in _tirnaktakiler(k)}
        olmayan = sorted(p for p in parcalar if not Path(p).exists())
        if olmayan:
            bulunan.append(f"{ad}: kancanın gösterdiği yer yok ({', '.join(olmayan)}); `kur` komutunu yeniden çalıştır.")
        elif parcalar and not any(Path(p).resolve() == Path(kasa).resolve() for p in parcalar):
            bulunan.append(f"{ad}: kancalar başka bir kasaya yazıyor.")
    for ad in JSON_ISTEMCILER:
        for dosya in _json_dosyalari(ev, ad):
            try:
                s = json.loads(dosya.read_text(encoding="utf-8")).get("mcpServers", {}).get("sinaps") if dosya.exists() else None
                parcalar = [s["command"], *s["args"]] if s else []
            except (OSError, ValueError, AttributeError, KeyError, TypeError) as h:
                bulunan.append(f"{ad}: {dosya} okunamadı ({type(h).__name__}).")
                continue
            if not s:
                bulunan.append(f"{ad}: hafıza araçları bağlı değil ({dosya}); `kur` komutunu yeniden çalıştır.")
            elif not all(Path(p).exists() for p in parcalar[:2]):
                bulunan.append(f"{ad}: sunucunun gösterdiği yer yok; `kur` komutunu yeniden çalıştır.")
            elif Path(parcalar[-1]).resolve() != Path(kasa).resolve():
                bulunan.append(f"{ad}: sunucu başka bir kasaya bağlı.")
    return bulunan


def _json_dosyalari(ev: Path, ad: str) -> list[Path]:
    """İstemcinin ayar dosyaları. Antigravity sürümüne göre iki yerden birini okur; ikisi de varsa ikisi de yazılır."""
    klasorler, asil = JSON_ISTEMCILER[ad]
    if not any((ev / k).is_dir() for k in klasorler):
        return []
    var = [ev / k / Path(asil).name for k in klasorler if (ev / k / Path(asil).name).exists()]
    return list({d.resolve(): d for d in var}.values()) or [ev / asil]


def _tirnakla(yol) -> str:
    """Çift tırnak: Windows'ta hem cmd hem Git Bash ters bölüyü korur. Öteki sistemlerde kabuğun özel saydıkları kaçırılır."""
    return f'"{yol}"' if sys.platform == "win32" else '"' + re.sub(r'([$`"\\])', r"\\\1", str(yol)) + '"'


def _tirnaktakiler(komut: str) -> list[str]:
    if sys.platform == "win32":
        return re.findall(r'"([^"]+)"', komut)
    return [re.sub(r"\\(.)", r"\1", p) for p in re.findall(r'"((?:[^"\\]|\\.)+)"', komut)]


def _bizim(kanca: dict) -> bool:
    return "sinaps.py" in kanca.get("command", "") and " kanca " in kanca["command"]


def kancalari_cikar(ayar: dict) -> dict:
    """Yalnız Sinaps'ın eklediği kancaları çıkarır, başkalarınınki yerinde kalır."""
    def bizim(grup: dict) -> bool:
        return any(_bizim(h) for h in grup.get("hooks", []))

    kalan = {olay: temiz for olay, gruplar in ayar.get("hooks", {}).items() if (temiz := [g for g in gruplar if not bizim(g)])}
    return {**{a: d for a, d in ayar.items() if a != "hooks"}, **({"hooks": kalan} if kalan else {})}


def _json_degistir(dosya: Path, degis) -> None:
    eski = dosya.read_text(encoding="utf-8") if dosya.exists() else ""
    veri = json.loads(eski) if eski.strip() else {}
    if not isinstance(veri, dict):
        raise ValueError(f"{dosya} beklenen biçimde değil, dokunulmadı.")
    yedek = dosya.with_name(dosya.name + YEDEK)
    if eski and not yedek.exists():
        shutil.copy2(dosya, yedek)
    hedef = dosya.resolve()  # ayar dosyası kısayolsa kısayol bozulmasın
    degistir(hedef, json.dumps(degis(veri), ensure_ascii=False, indent=2) + "\n", hedef.stat().st_mode & 0o777 if eski else 0o600)
