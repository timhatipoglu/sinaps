"""Git ile konuşan tek yer. Kasanın sürümleri ve çalışılan reponun durumu buradan okunur."""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

# Kasanın commit'leri kullanıcının git ayarına (imza, kanca, kimlik) bağlı olmasın.
_KASA_AYARI = [
    "-c", "user.name=sinaps", "-c", "user.email=sinaps@localhost",
    "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}",
]


class SurumHatasi(RuntimeError):
    pass


class Repo:
    def __init__(self, yer: Path | str):
        self.yer = Path(yer)

    def dene(self, *komut: str, sure: float = 30) -> tuple[int, str]:
        """(çıkış kodu, çıktı). Git yoksa ya da süre dolarsa kod -1'dir."""
        ortam = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        try:
            s = subprocess.run(
                ["git", "-c", "core.quotePath=off", *komut],
                cwd=self.yer, env=ortam, timeout=sure, stdin=subprocess.DEVNULL, capture_output=True,
            )
        except (OSError, subprocess.SubprocessError) as h:
            return -1, type(h).__name__
        akis = s.stdout if s.returncode == 0 else s.stderr or s.stdout
        return s.returncode, akis.decode("utf-8", "replace").rstrip("\n")

    def yap(self, *komut: str, sure: float = 30) -> str:
        kod, cikti = self.dene(*komut, sure=sure)
        if kod:
            fiil = next((k for k in komut if not k.startswith("-") and "=" not in k), "")
            raise SurumHatasi(f"git {fiil} başarısız: {adressiz(cikti)[:240]}")
        return cikti

    def sor(self, *komut: str) -> str:
        """Yanıt yoksa boş dize."""
        kod, cikti = self.dene(*komut)
        return cikti if kod == 0 else ""

    def var(self) -> bool:
        return self.yer.is_dir() and self.sor("rev-parse", "--git-dir") != ""

    def bas(self) -> str:
        return self.sor("rev-parse", "--verify", "--quiet", "HEAD")

    def dal(self) -> str:
        return self.sor("symbolic-ref", "--short", "--quiet", "HEAD")

    def kaydet(self, yollar: list[str], ileti: str) -> str | None:
        """Yalnız verilen yolları commit'ler. Değişen bir şey yoksa None."""
        if not yollar or not self.var():
            return None
        for deneme in range(6):
            kod, cikti = self.dene("add", "--", *yollar)
            if kod == 0:
                if self.dene("diff", "--cached", "--quiet", "--", *yollar)[0] == 0:
                    return None
                kod, cikti = self.dene(*_KASA_AYARI, "commit", "--quiet", "--message", ileti, "--", *yollar)
            if kod == 0:
                return self.bas()
            if "index.lock" not in cikti:
                break
            time.sleep(0.15 * (deneme + 1))  # başka bir git süreci işini bitirsin
        raise SurumHatasi(f"git commit başarısız: {cikti[:240]}")

    def birlestir(self, dal: str) -> bool:
        return self.dene(*_KASA_AYARI, "merge", "--quiet", "--no-edit", dal, sure=60)[0] == 0

    def birlestirmeyi_bitir(self) -> None:
        self.yap(*_KASA_AYARI, "commit", "--quiet", "--no-edit")

    def degisen(self, bas: str | None, an: float) -> list[str]:
        """`an`dan sonra değişen dosyalar: yeni commit'lerdekiler ve henüz commit'lenmemiş olanlar."""
        kok = Path(self.sor("rev-parse", "--show-toplevel") or self.yer)
        repo = Repo(kok)
        bulunan = set()
        if bas and bas != repo.bas():
            bulunan.update(repo.sor("log", "--format=", "--name-only", "-z", f"{bas}..HEAD").replace("\n", "\0").split("\0"))
        for kayit in repo.sor("status", "--porcelain", "--untracked-files=all", "--no-renames", "-z").split("\0"):
            yol = kayit[3:]
            try:
                if yol and (kok / yol).stat().st_mtime >= an:
                    bulunan.add(yol)
            except OSError:
                continue  # silinen dosyanın ne zaman silindiği bilinmez
        return sorted(bulunan - {""})


def adressiz(metin: str) -> str:
    """Adresin içindeki kullanıcı adı ve parolayı iletiden çıkarır."""
    return re.sub(r"://[^/\s@]+@", "://", metin)


def repo_kimligi(yer: Path | str) -> dict | None:
    """Çalışılan reponun projeyi tanımaya yarayan bilgisi. Ek çalışma ağacı (worktree) asıl repoya sayılır."""
    r = Repo(yer)
    if not r.var():
        return None
    ortak = Path(yer, r.sor("rev-parse", "--git-common-dir")).resolve()
    asil = ortak.parent if ortak.name == ".git" else Path(r.sor("rev-parse", "--show-toplevel") or yer)
    return {"ad": asil.name, "uzak": uzak_anahtari(r.sor("remote", "get-url", "origin")), "dal": r.dal(), "bas": r.bas()}


def uzak_anahtari(adres: str) -> str:
    """Aynı reponun ssh ve https adreslerini tek yazıma indirir: `github.com/kisi/repo`."""
    m = re.match(r"(?:\w+://)?(?:[^@/]+@)?([\w.-]+)(?::\d+)?[:/]+(.+?)(?:\.git)?/*$", adres.strip())
    return f"{m[1]}/{m[2]}".lower() if m else ""
