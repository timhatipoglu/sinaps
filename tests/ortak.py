"""Testlerin ortak zemini: her test kendi geçici ev klasöründe ve kasasında çalışır."""

import atexit
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sinaps import kanca, kayit, mcp  # noqa: E402
from sinaps.depo import Depo  # noqa: E402
from sinaps.kurulum import Kurulum  # noqa: E402

# Git her commit'ten sonra ayrık bir bakım süreci başlatır; geçici klasör silinirken içine yazıp testi düşürüyordu.
os.environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="maintenance.auto", GIT_CONFIG_VALUE_0="false")

BETIK = Path(__file__).resolve().parents[1] / "sinaps.py"
GEREKCE = "Su saati yanlış okunduğu için fatura iki kez kesildi; tek kaynak sayaç kaydıdır."
SOZCUK = ["sayaç", "fatura", "meter"]


def git(yer, *komut) -> str:
    return subprocess.run(["git", *komut], cwd=yer, check=True, capture_output=True, text=True).stdout.strip()


@functools.cache
def _bos_kasa() -> Path:
    gecici = tempfile.TemporaryDirectory()
    atexit.register(gecici.cleanup)
    yer = Path(gecici.name).resolve()
    Kurulum(yer / "ev", dis_komut=lambda k: "").kur(str(yer / "kasa"), None, ())
    return yer / "kasa"


class Zemin(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.yer = Path(gecici.name).resolve()
        self.depo = self.kasa_ac("kasa")

    def kasa_ac(self, ad, uzak=None) -> Depo:
        if uzak:
            Kurulum(self.yer / f"ev-{ad.replace('/', '-')}", dis_komut=lambda k: "").kur(str(self.yer / ad), uzak, ())
        else:  # kurulum bir kez yapılır, testler kopyasıyla çalışır
            shutil.copytree(_bos_kasa(), self.yer / ad)
        return Depo(self.yer / ad)

    def calisma(self, ad="defter", uzak=None) -> Path:
        yer = self.yer / ad
        yer.mkdir(parents=True)
        (yer / "ana.py").write_text("bir\n")
        git(yer, "init", "-q", "-b", "main")
        git(yer, "add", ".")
        git(yer, "-c", "user.name=d", "-c", "user.email=d@d", "commit", "-qm", "baş")
        if uzak:
            git(yer, "remote", "add", "origin", uzak)
        time.sleep(0.02)
        return yer

    def yaz(self, baslik="Fatura sayaç kaydından hesaplanır", gerekce=GEREKCE, anahtar=SOZCUK, tur="karar", **ek):
        return kayit.yaz(self.depo, tur, baslik, gerekce, anahtar, **ek)

    def kanca(self, olay, **girdi):
        y = kanca.calistir(olay, girdi, str(self.depo.kok))
        return json.loads(y) if y else None

    def eklenen(self, olay, **girdi) -> str:
        y = self.kanca(olay, **girdi)
        return y["hookSpecificOutput"]["additionalContext"] if y else ""

    def arac(self, ad, **girdi):
        y = mcp.yanitla(str(self.depo.kok), {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": ad, "arguments": girdi}})["result"]
        return y["content"][0]["text"], y.get("isError", False)

    def dosya(self, yol) -> str:
        return (self.depo.kok / yol).read_text(encoding="utf-8")
