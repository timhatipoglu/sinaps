"""Son yazılanı geri alma.

Geçmiş silinmez: eski hâl yeni bir commit olarak geri konur. Böylece geri alma da geri alınabilir ve eşitleme bozulmaz.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from .depo import OZET, Depo, DepoHatasi, degistir
from .indeks import Indeks

_ALINABILIR = re.compile(r"sinaps: (karar|ders|bağ|geçersiz|oturum|doğrulandı|geri alındı) · ")
_BICIM = "--format=%H%x1f%ad%x1f%s"


def yazilanlar(depo: Depo, n: int = 10) -> list[dict]:
    """Geri alınabilecek son yazmalar, yeniden eskiye."""
    satirlar = depo.repo.sor("log", "--no-merges", "-n", str(n * 5), "--date=format:%Y-%m-%d %H:%M", _BICIM).split("\n")
    hepsi = [dict(zip(("commit", "zaman", "is"), s.split("\x1f"))) for s in satirlar if s]
    return [{**h, "commit": h["commit"][:12], "is": h["is"].removeprefix("sinaps: ")} for h in hepsi if _ALINABILIR.match(h["is"])][:n]


def geri_al(depo: Depo, commit: str) -> dict:
    """Bir yazmanın değiştirdiği belgeleri önceki hâline döndürür. Sonradan değişmiş belge varsa hiçbirine dokunmaz."""
    if depo.salt_okunur:
        raise DepoHatasi("Kasa daha yeni bir Sinaps sürümüyle yazılmış; bu sürüm yalnız okuyabilir.")
    if not re.fullmatch(r"[0-9a-f]{7,40}", str(commit)):
        raise DepoHatasi("Commit kimliği geçersiz; yazma aracının yanıtındaki `commit` değerini ver.")
    r = depo.repo
    sha = r.sor("rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
    if not sha or r.dene("merge-base", "--is-ancestor", sha, "HEAD")[0]:
        raise DepoHatasi(f"Kasada böyle bir yazma yok: {commit}")
    baslik = r.sor("log", "-1", "--format=%s", sha)
    if not _ALINABILIR.match(baslik) or not r.sor("rev-parse", "--verify", "--quiet", f"{sha}^"):
        raise DepoHatasi("Yalnız Sinaps'ın yazdığı kayıtlar geri alınır; bu commit onlardan değil.")
    yollar = [y for y in r.sor("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "-z", sha).split("\0") if y and PurePosixPath(y).name != OZET]
    with depo.sira():
        eskiler = {}
        for yol in map(depo.yol_denetle, yollar):
            simdi = (depo.kok / yol).read_text(encoding="utf-8").rstrip("\n") if depo.var(yol) else None
            if simdi != _surumdeki(depo, sha, yol):
                raise DepoHatasi(f"Bu belge sonradan değişmiş, geri alınmadı: {yol}. Önce sonraki yazmayı geri al ya da kaydı `gecersiz` yap.")
            eskiler[yol] = _surumdeki(depo, f"{sha}^", yol)
        silinen = [y for y, metin in eskiler.items() if metin is None]
        _bagli_mi(depo, silinen, set(eskiler))
        for yol, metin in eskiler.items():
            if metin is None:
                (depo.kok / yol).unlink(missing_ok=True)
            else:
                degistir(depo.kok / yol, metin + "\n")
        ozetler = depo.ozetle({str(PurePosixPath(y).parent) for y in eskiler})
        yeni = r.kaydet([*eskiler, *ozetler], f"sinaps: geri alındı · {baslik.removeprefix('sinaps: ')}")
    return {"geri_alinan": baslik.removeprefix("sinaps: "), "kaldirilan": silinen, "eski_haline_donen": [y for y in eskiler if y not in silinen], "commit": yeni}


def _surumdeki(depo: Depo, sha: str, yol: str) -> str | None:
    kod, metin = depo.repo.dene("show", f"{sha}:{yol}")
    return None if kod else metin


def _bagli_mi(depo: Depo, silinen: list[str], birlikte: set[str]) -> None:
    """Başka kayıtların gösterdiği kayıt kaldırılırsa bağlar boşa düşer; önce onlar geri alınmalı."""
    with Indeks(depo) as ind:
        for yol in silinen:
            sorgu = "SELECT k.yol FROM bag b JOIN kayit k ON k.no=b.no WHERE b.hedef=? AND k.tur<>'index'"
            gosteren = sorted({y for (y,) in ind.vt.execute(sorgu, (PurePosixPath(yol).stem,))} - birlikte)
            if gosteren:
                raise DepoHatasi(f"{yol} kaydını başka belgeler gösteriyor ({', '.join(gosteren[:3])}). Önce onları geri al ya da bu kaydı `gecersiz` yap.")
