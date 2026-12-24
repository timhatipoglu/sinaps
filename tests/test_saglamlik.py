"""Kopmayan oturum, görünür hata, yedek, bağlantı denetimi ve kaydın tamamını okuma."""

import json
import os
import subprocess
import time
from pathlib import Path
from unittest import mock

from tests.ortak import BETIK, Zemin, git

from sinaps import denetim, kanca, mcp, saglik, yedek
from sinaps.depo import Depo, DepoHatasi
from sinaps.kurulum import Kurulum, sorunlar
from sinaps.oturum import Oturum, eskileri_sil, kapat

ANLATIM = "sayac.py eklendi; faturayı sayaç kaydından hesaplıyor ve elle sınandı."


class AyniIs(Zemin):
    def setUp(self):
        super().setUp()
        self.r = self.calisma()
        (self.r / "alt").mkdir()
        self.g = {"session_id": "s1", "cwd": str(self.r)}
        self.kimlik = self.eklenen("oturum-basi", **self.g).split("oturum ")[1].split()[0]

    def test_alt_klasore_gecince_oturum_surer(self):
        self.kanca("mesaj", **self.g, prompt="faturayı sayaçtan hesapla")
        alt = {**self.g, "cwd": str(self.r / "alt")}
        self.kanca("sikisma", **alt)
        p = self.eklenen("oturum-basi", **alt, source="compact")
        self.assertIn(f"oturum {self.kimlik}", p)
        self.assertIn("- faturayı sayaçtan hesapla", p)

    def test_repo_olmayan_klasore_gecince_yeni_oturum(self):
        (self.yer / "bos").mkdir()
        self.assertNotIn(self.kimlik, self.eklenen("oturum-basi", session_id="s1", cwd=str(self.yer / "bos"), source="compact"))

    def test_kendi_kaldigi_yer_baskasininkinden_once_gelir(self):
        kapat(self.depo, self.kimlik, ANLATIM, "Kendi işimin ikinci adımı")
        o = Oturum.ac(self.depo, str(self.r), "codex")
        kapat(self.depo, o.kimlik, ANLATIM, "Başkasının işi")
        p = self.eklenen("oturum-basi", **self.g, source="compact")
        self.assertLess(p.index("Kaldığın yer: Kendi işimin"), p.index("Öteki oturumlarda sırada"))
        self.assertIn("Başkasının işi", p)
        self.assertEqual(p.count("Kendi işimin ikinci adımı"), 1)

    def test_eski_yerel_durum_silinir_kayit_kalir(self):
        yol = kapat(self.depo, self.kimlik, ANLATIM, "devam")["kayit"]
        klasor = self.depo.yerel("oturumlar", "x").parent
        (klasor / "baska.txt").write_text("motorun değil")
        for d in klasor.iterdir():
            os.utime(d, (time.time() - 40 * 86400,) * 2)
        taze = Oturum.ac(self.depo, str(self.r), "codex", "s2")
        self.assertEqual(eskileri_sil(self.depo), 2)
        self.assertEqual({d.name for d in klasor.iterdir() if d.suffix}, {"baska.txt", f"{taze.kimlik}.json"})
        self.assertTrue(Oturum.istemciden(self.depo, "s2"))
        self.assertTrue(self.depo.var(yol))


class Gorunur(Zemin):
    def test_kanca_hatasi_saglikta_gorunur(self):
        with mock.patch.object(kanca, "acilis", side_effect=RuntimeError("indeks\nbozuldu")), mock.patch("sys.stderr"):
            self.assertIsNone(self.kanca("oturum-basi", session_id="s", cwd=str(self.yer)))
        self.assertTrue(any("kanca oturum-basi: indeks bozuldu" in u for u in saglik.olc(self.depo)["uyarilar"]))
        self.assertEqual(git(self.depo.kok, "status", "--porcelain"), "")

    def test_gunluk_buyumez_eskiyen_soylenmez(self):
        for i in range(saglik.GUNLUK_SATIR + 9):
            saglik.hata_yaz(self.depo, "deneme", i)
        self.assertEqual(len(saglik.son_hatalar(self.depo)), saglik.GUNLUK_SATIR)
        self.depo.yerel(saglik.GUNLUK).write_text("2020-01-01 10:00 deneme: eski\n")
        self.assertEqual(saglik.son_hatalar(self.depo), [])

    def test_arka_plan_esitleme_hatasi_yazilir(self):
        git(self.depo.kok, "remote", "add", "origin", str(self.yer / "yok.git"))
        s = subprocess.run([os.sys.executable, str(BETIK), "esitle", "--sessiz", "--kasa", str(self.depo.kok)], capture_output=True)
        self.assertEqual(s.returncode, 1)
        self.assertIn("eşitleme: Uzak repoya ulaşılamadı", saglik.son_hatalar(self.depo)[0])

    def test_baglanti_sorunlari(self):
        ev = self.yer / "ev2"
        self.assertEqual(sorunlar(self.depo.kok, ev), [])
        (ev / ".claude").mkdir(parents=True)
        self.assertIn("kanca eksik", sorunlar(self.depo.kok, ev)[0])
        k = Kurulum(ev, dis_komut=lambda k: "", bul=lambda a: "/x")
        k.kur(str(self.depo.kok), None, ("claude",))
        self.assertEqual(sorunlar(self.depo.kok, ev), [])
        self.assertIn("başka bir kasaya", sorunlar(self.yer, ev)[0])
        ayar = ev / ".claude/settings.json"
        ayar.write_text(ayar.read_text().replace(json.dumps(str(BETIK))[1:-1], "/tasindi/sinaps.py"))
        self.assertIn("/tasindi/sinaps.py", sorunlar(self.depo.kok, ev)[0])
        ayar.write_text("{bozuk")
        self.assertIn("okunamadı", sorunlar(self.depo.kok, ev)[0])


class Yedek(Zemin):
    def setUp(self):
        super().setUp()
        self.disk = self.yer / "disk"
        self.disk.mkdir()

    def test_yedekten_geri_yuklenir(self):
        self.assertIn("kopyası yok", saglik.yedek_uyarisi(self.depo))
        k = self.yaz()
        s = yedek.yedekle(self.depo, str(self.disk))
        self.assertNotIn("kaydedilmemis", s)
        git(self.yer, "clone", "-q", s["yedek"], "geri")
        self.assertEqual((self.yer / "geri" / k["dosya"]).read_text(), (self.depo.kok / k["dosya"]).read_text())
        self.assertEqual(saglik.yedek_uyarisi(self.depo), "")
        self.depo.yerel("yedek").write_text(str(time.time() - 9 * 86400))
        self.assertIn("9 gün önce", saglik.yedek_uyarisi(self.depo))

    def test_kaydedilmemis_not_bildirilir_ozel_klasor_sayilmaz(self):
        (self.depo.kok / "notlar/elle.md").write_text("elle yazdım")
        (self.depo.kok / "kisisel/BENIOKU.md").write_text("özel")
        self.assertEqual(yedek.yedekle(self.depo, str(self.disk))["kaydedilmemis"], 1)

    def test_en_yeni_bes_yedek_kalir_baska_dosyaya_dokunulmaz(self):
        for i in range(7):
            (self.disk / f"kasa-2020010{i + 1}-000000.bundle").write_text("eski")
        (self.disk / "kasa-notlarim.bundle").write_text("kullanıcının")
        (self.disk / "oteki-20200101-000000.bundle").write_text("başka kasa")
        yedek.yedekle(self.depo, str(self.disk))
        kalan = {p.name for p in self.disk.iterdir()}
        self.assertEqual(len(kalan), yedek.SAKLANAN + 2)
        self.assertLessEqual({"kasa-notlarim.bundle", "oteki-20200101-000000.bundle"}, kalan)

    def test_yanlis_yer(self):
        for yer in (self.yer / "takili-degil", self.depo.kok / "notlar"):
            with self.assertRaises(DepoHatasi):
                yedek.yedekle(self.depo, str(yer))


class Okuma(Zemin):
    def oku(self, kimlik, **ek):
        return mcp.cagir(str(self.depo.kok), "oku", {"kimlik": kimlik, **ek})

    def test_tamami_baglariyla_gelir(self):
        a = self.yaz()
        b = self.yaz("Toplantılar salı günü yapılır", "Herkesin boş olduğu tek gün salı; cuma denenmişti olmadı.", ["takvim", "meeting"],
                     baglar=[{"kimlik": a["kimlik"], "tur": "dayanir", "neden": "fatura günü salıya denk geliyor"}])
        m = self.oku(a["kimlik"])
        self.assertIn("fatura iki kez kesildi", m)
        self.assertIn(b["kimlik"], m)

    def test_uzun_kayit_parca_parca(self):
        (self.depo.kok / "notlar/uzun.md").write_text("bas " + "x" * 9000 + " son")
        m = self.oku("uzun")
        self.assertLess(len(m), mcp.OKU_SINIRI + 200)
        self.assertNotIn(" son", m)
        self.assertIn(" son", self.oku("uzun", bas=mcp.OKU_SINIRI))

    def test_ozel_ve_disaridaki_okunmaz(self):
        (self.depo.kok / "kisisel/gunluk.md").write_text("sır")
        (self.yer / "disarida.md").write_text("sır")
        for k in ("gunluk", "kisisel/gunluk.md", "../disarida.md", str(self.yer / "disarida.md")):
            with self.assertRaises(ValueError):
                self.oku(k)


class Baglanabilir(Zemin):
    def test_yalniz_kalan_ciftler_onerilir_baglaninca_duser(self):
        a = self.yaz("Fatura sayaç kaydından hesaplanır, elle okuma kullanılmaz", anahtar=["sayaç", "fatura", "okuma", "tahakkuk"])
        b = self.yaz("Sayaç okuması fatura gününden bir gün önce alınır", anahtar=["okuma takvimi", "sayaç", "tahakkuk", "gecikme"])
        self.yaz("Toplantılar salı günü yapılır", anahtar=["takvim", "meeting"])
        for baslik, anahtar in (("Bahçe kovası yeşile boyanır", ["renk", "fırça"]), ("Kedi maması akşam verilir", ["hayvan", "öğün"]),
                                ("Bisiklet lastiği ayda bir şişirilir", ["pompa", "basınç"]), ("Çatı oluğu ekimde temizlenir", ["yaprak", "merdiven"])):
            self.yaz(baslik, anahtar=anahtar)
        s = denetim.denetle(self.depo)["baglanabilir"]
        self.assertEqual(s["sayi"], 1)
        self.assertEqual({s["ornek"][0]["kayit"]["kimlik"], s["ornek"][0]["yakini"]["kimlik"]}, {a["kimlik"], b["kimlik"]})
        mcp.cagir(str(self.depo.kok), "bagla", {"kaynak": b["kimlik"], "hedef": a["kimlik"], "tur": "gelistirir", "neden": "hesabın girdisi bu okuma"})
        self.assertNotIn("baglanabilir", denetim.denetle(Depo(self.depo.kok)))
