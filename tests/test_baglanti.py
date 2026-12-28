import io
import json
import subprocess
import sys

from tests.ortak import BETIK, GEREKCE, SOZCUK, Zemin, git

from sinaps import kayit, mcp
from sinaps.esitle import esitle
from sinaps.indeks import Indeks
from sinaps.kurulum import YEDEK, Kurulum, kancalari_cikar


class Mcp(Zemin):
    def test_protokol(self):
        istekler = [
            {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "yok"},
        ]
        girdi = io.BytesIO(b"\n".join([json.dumps(i).encode() for i in istekler] + [b"bozuk", b""]))
        cikti = io.BytesIO()
        mcp.sun(str(self.depo.kok), girdi, cikti)
        y = [json.loads(s) for s in cikti.getvalue().splitlines()]
        self.assertEqual(y[0]["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual({t["name"] for t in y[1]["result"]["tools"]}, {"baglam", "ara", "oku", "karar", "ders", "bagla", "gecersiz", "geri_al", "denetle", "zaman", "gozden_gecir", "kapat"})
        self.assertEqual([x["error"]["code"] for x in y[2:]], [-32601, -32700])

    def test_akis(self):
        r = self.calisma()
        kimlik = self.arac("baglam", cwd=str(r), istemci="cursor")[0].split("oturum ")[1].split()[0]
        k, hata = self.arac("karar", karar="Fatura sayaç kaydından hesaplanır", neden=GEREKCE, anahtar=SOZCUK, kapsam="proje", kimlik=kimlik)
        self.assertFalse(hata)
        k = json.loads(k)
        d = json.loads(self.arac("ders", ders="Sayaç her ay sıfırlanır", baglam=GEREKCE, anahtar=SOZCUK, kapsam="genel")[0])
        self.assertFalse(self.arac("bagla", kaynak=k["kimlik"], hedef=d["kimlik"], tur="dayanir", neden="hesap bu bilgiye dayanıyor")[1])
        self.assertIn(d["kimlik"], self.arac("ara", sorgu="fatura", cwd=str(r))[0])
        self.assertFalse(self.arac("kapat", kimlik=kimlik, yapilan="Karar ve ders yazıldı, ikisi birbirine bağlandı.", siradaki="uygula")[1])
        self.assertFalse(self.arac("gecersiz", eski=k["kimlik"], neden="Artık uygulanmıyor")[1])

    def test_hatalar_metin_olarak_doner(self):
        for ad, girdi, beklenen in (("yok", {}, "araç yok"), ("ara", {}, "Eksik alan: sorgu"), ("kapat", {"kimlik": "ffffffffffff", "yapilan": "x", "siradaki": "y"}, "bulunamadı"),
                                    ("karar", {"karar": "Projesiz proje kararı", "neden": GEREKCE, "anahtar": SOZCUK, "kapsam": "proje"}, "Proje belli değil")):
            metin, hata = self.arac(ad, **girdi)
            self.assertTrue(hata)
            self.assertIn(beklenen, metin)


class KurulumTesti(Zemin):
    def kurulum(self, **ek):
        self.komutlar = []
        return Kurulum(self.yer / "ev", python="/py", dis_komut=lambda k: self.komutlar.append(k) or "", bul=lambda ad: ad, **ek)

    def setUp(self):
        super().setUp()
        for k in (".claude", ".cursor", ".codex"):
            (self.yer / "ev" / k).mkdir(parents=True)

    def test_dene_iz_birakmaz(self):
        s = self.kurulum(dene=True).kur(str(self.yer / "yeni"))
        self.assertGreater(len(s["adimlar"]), 10)
        self.assertFalse((self.yer / "yeni").exists())
        self.assertEqual(self.komutlar, [])
        self.assertEqual(list((self.yer / "ev/.claude").iterdir()), [])

    def test_baskasinin_ayari_korunur_iki_kurulum_ciftlemez_kaldirilir(self):
        ayar = self.yer / "ev/.claude/settings.json"
        benim = {"model": "m", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "benim"}]}]}}
        ayar.write_text(json.dumps(benim))
        cursor = self.yer / "ev/.cursor/mcp.json"
        cursor.write_text('{"mcpServers": {"baska": {"command": "b"}}}')
        for _ in range(2):
            self.kurulum().kur(str(self.yer / "yeni"))
        v = json.loads(ayar.read_text())
        self.assertEqual([len(v["hooks"][o]) for o in ("SessionStart", "UserPromptSubmit", "Stop", "PreCompact", "SessionEnd")], [1, 1, 2, 1, 1])
        self.assertIn(f'kanca dur --kasa "{self.yer / "yeni"}"', v["hooks"]["Stop"][1]["hooks"][0]["command"])
        self.assertEqual(json.loads(ayar.with_name("settings.json" + YEDEK).read_text()), benim)
        self.assertEqual(set(json.loads(cursor.read_text())["mcpServers"]), {"baska", "sinaps"})
        self.assertTrue((self.yer / "ev/.codex/hooks.json").exists())
        self.assertIn(["claude", "mcp", "add", "sinaps", "-s", "user", "--", "/py"], [k[:8] for k in self.komutlar])
        self.kurulum().kaldir()
        self.assertEqual(json.loads(ayar.read_text()), benim)
        self.assertEqual(set(json.loads(cursor.read_text())["mcpServers"]), {"baska"})
        self.assertTrue((self.yer / "yeni/SINAPS.md").exists())

    def test_antigravity(self):
        dosya = self.yer / "ev/.gemini/config/mcp_config.json"
        (self.yer / "ev/.gemini").mkdir()  # yalnız Gemini CLI kurulu: Antigravity yok, dokunulmaz
        self.kurulum().kur(str(self.yer / "yeni"))
        self.assertFalse(dosya.exists())
        dosya.parent.mkdir()
        dosya.write_text('{"mcpServers": {"baska": {"serverUrl": "u"}}}')
        for _ in range(2):
            self.kurulum().kur(str(self.yer / "yeni"))
        v = json.loads(dosya.read_text())["mcpServers"]
        self.assertEqual(v["baska"], {"serverUrl": "u"})
        self.assertEqual((v["sinaps"]["command"], v["sinaps"]["args"][1:]), ("/py", ["mcp", "--kasa", str(self.yer / "yeni")]))
        self.kurulum().kaldir()
        self.assertEqual(set(json.loads(dosya.read_text())["mcpServers"]), {"baska"})

    def test_antigravity_ayari_yoksa_acilir(self):
        (self.yer / "ev/.gemini/antigravity").mkdir(parents=True)
        self.kurulum().kur(str(self.yer / "yeni"), istemciler=("antigravity",))
        self.assertIn("sinaps", json.loads((self.yer / "ev/.gemini/config/mcp_config.json").read_text())["mcpServers"])

    def test_var_olan_kasa(self):
        k = self.yer / "obsidian"
        k.mkdir()
        (k / "CLAUDE.md").write_text("benim")
        (k / "eski.md").write_text("not")
        self.kurulum().kur(str(k), istemciler=())
        self.assertEqual((k / "CLAUDE.md").read_text(), "benim")
        durum = git(k, "status", "--porcelain")
        self.assertIn("eski.md", durum)
        self.assertIn("CLAUDE.md", durum)

    def test_tehlikeli_uzak_adres(self):
        for adres in ("--upload-pack=x", "ext::sh -c x"):
            with self.assertRaises(ValueError):
                self.kurulum().kur(str(self.yer / "yeni"), adres)

    def test_kancalari_cikar_bos(self):
        self.assertEqual(kancalari_cikar({"a": 1}), {"a": 1})


class Esitleme(Zemin):
    def setUp(self):
        super().setUp()
        self.uzak = self.yer / "uzak.git"
        git(self.yer, "init", "-q", "--bare", "-b", "main", str(self.uzak))
        self.ev = self.kasa_ac("evde", str(self.uzak))
        self.assertEqual(esitle(self.ev)["durum"], "tamam")
        git(self.yer, "clone", "-q", str(self.uzak), "iste")
        self.is_ = self.kasa_ac("iste", str(self.uzak))

    def test_ikinci_bilgisayar_kasayi_indirir(self):
        k = kayit.yaz(self.ev, "karar", "Evde alınan bir karar", GEREKCE, SOZCUK)
        esitle(self.ev)
        yeni = self.kasa_ac("tasinan/kasa", str(self.uzak))
        with Indeks(yeni) as ind:
            self.assertEqual(ind.ara("evde alınan karar")[0]["kimlik"], k["kimlik"])
        self.assertTrue(yeni.ayar["esitleme"])
        kayit.yaz(yeni, "karar", "Taşınan bilgisayarda alınan karar", GEREKCE, SOZCUK)
        self.assertEqual([esitle(d)["durum"] for d in (yeni, self.ev)], ["tamam"] * 2)
        with Indeks(self.ev) as ind:
            self.assertEqual(len(ind.hepsi("karar")), 2)

    def test_indirilemeyen_kasa_iz_birakmaz(self):
        with self.assertRaises(ValueError):
            Kurulum(self.yer / "ev-x", dis_komut=lambda k: "").kur(str(self.yer / "olmayan"), str(self.yer / "yok.git"))
        self.assertFalse((self.yer / "olmayan").exists())
        self.assertFalse((self.yer / "ev-x").exists())

    def test_iki_bilgisayar_ayni_anda_yazar(self):
        self.assertTrue(self.ev.ayar["esitleme"] and self.is_.ayar["esitleme"])
        for depo, ad in ((self.ev, "Evde"), (self.is_, "İşte")):
            kayit.yaz(depo, "karar", f"{ad} alınan bir karar", GEREKCE, SOZCUK)
        for depo in (self.ev, self.is_, self.ev):
            self.assertEqual(esitle(depo), {"durum": "tamam", "mesaj": "Eşitlendi."})
        for depo in (self.ev, self.is_):
            with Indeks(depo) as ind:
                self.assertEqual(len(ind.hepsi("karar")), 2)
            ozet = (depo.kok / "kararlar/INDEX.md").read_text(encoding="utf-8")
            self.assertIn("Evde alınan", ozet)
            self.assertIn("İşte alınan", ozet)
            self.assertEqual(git(depo.kok, "status", "--porcelain"), "")

    def test_gercek_cakisma_geri_alinir(self):
        for depo, metin in ((self.ev, "evdeki"), (self.is_, "işteki")):
            (depo.kok / "hafiza.md").write_text(metin + "\n", encoding="utf-8")
        self.assertEqual(esitle(self.ev)["durum"], "tamam")
        self.assertEqual(esitle(self.is_)["durum"], "cakisma")
        self.assertEqual((self.is_.kok / "hafiza.md").read_text(encoding="utf-8"), "işteki\n")
        self.assertFalse((self.is_.kok / ".git/MERGE_HEAD").exists())

    def test_gizli_veri_gonderilmez(self):
        for icerik in ("ANAHTAR_TOKEN=" + "a1b2c3" * 5, "vatandaş 10000000146"):
            (self.ev.kok / "notlar/sizinti.md").write_text(icerik)
            s = esitle(self.ev)
            self.assertEqual(s["durum"], "engellendi")
            self.assertIn("notlar/sizinti.md", s["mesaj"])
            self.assertNotIn(icerik.split()[-1], s["mesaj"])
        self.assertNotIn("sizinti", git(self.uzak, "log", "--name-only", "--format=", "main"))

    def test_ozel_klasor_gonderilmez(self):
        (self.ev.kok / ".gitignore").write_text(".sinaps/\n")
        for ad in ("gunluk.md", "BENIOKU.md"):
            (self.ev.kok / "kisisel" / ad).write_text("özel günlük")
        self.assertEqual(esitle(self.ev)["durum"], "tamam")
        self.assertNotIn("gunluk", git(self.uzak, "ls-tree", "-r", "--name-only", "main"))
        self.assertNotIn("özel günlük", git(self.uzak, "show", "main:kisisel/BENIOKU.md"))
        self.assertTrue((self.ev.kok / "kisisel/gunluk.md").exists())

    def test_uzak_yok_ve_ulasilamiyor(self):
        self.assertEqual(esitle(self.depo)["durum"], "uzak-yok")
        self.uzak.rename(self.yer / "tasindi")
        self.assertEqual(esitle(self.ev)["durum"], "hata")


class Komut(Zemin):
    def calistir(self, *arg, girdi=""):
        return subprocess.run([sys.executable, str(BETIK), *arg, "--kasa", str(self.depo.kok)], input=girdi, capture_output=True, text=True, encoding="utf-8")

    def test_kayit_ara_harita_saglik(self):
        k = self.calistir("karar", "--karar", "Fatura sayaç kaydından hesaplanır", "--neden", GEREKCE, "--anahtar", "sayaç, meter")
        self.assertEqual(k.returncode, 0, k.stderr)
        self.assertIn("Fatura sayaç", self.calistir("ara", "meter").stdout)
        self.assertIn("harita.html", self.calistir("harita").stdout)
        self.assertEqual(json.loads(self.calistir("saglik").stdout)["sayilar"]["karar"], 1)
        self.assertEqual(self.calistir("karar", "--karar", "Nedensiz bir karar", "--neden", "x", "--anahtar", "a,b").returncode, 1)

    def test_kanca_hic_hata_vermez(self):
        y = self.calistir("kanca", "oturum-basi", girdi=json.dumps({"session_id": "s", "cwd": str(self.calisma())}))
        self.assertIn("açılış paketi", json.loads(y.stdout)["hookSpecificOutput"]["additionalContext"])
        bozuk = self.calistir("kanca", "mesaj", girdi="json değil")
        self.assertEqual((bozuk.returncode, bozuk.stdout), (0, ""))

    def test_mcp_sureci(self):
        y = self.calistir("mcp", girdi='{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
        self.assertEqual(json.loads(y.stdout), {"jsonrpc": "2.0", "id": 1, "result": {}})
