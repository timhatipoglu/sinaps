import os
import unittest

from tests.ortak import Zemin, git

from sinaps.belge import Belge, bag_satiri
from sinaps.depo import OZET, OZET_CIZGISI, Depo, DepoHatasi, YolYasak
from sinaps.dil import dosya_adi, katla, kok, sozcukler
from sinaps.indeks import DOSYA
from sinaps.gizlilik import GizliVeri, denetle, iban_mi, kart_mi, kisisel, sirlar, tc_mi
from sinaps.surum import adressiz, uzak_anahtari


class Dil(unittest.TestCase):
    def test_katlama(self):
        self.assertEqual({katla(s) for s in ("IŞIK", "ışık", "İŞIK", "isik")}, {"isik"})
        self.assertEqual(dosya_adi("Çöp: ayrı mı? Evet!"), "cop-ayri-mi-evet")
        self.assertEqual(dosya_adi("…"), "adsiz")

    def test_ekler_ayni_koke_iner(self):
        self.assertEqual(kok("kararlardan"), kok("kararimiz"))
        self.assertEqual(sozcukler("Bu fatura ve o sayaç için"), ["fatura", "sayac"])

    def test_latin_disi_yazi_kaybolmaz(self):
        self.assertEqual(sozcukler("種もみ 호롱기담"), sozcukler("種もみ 호롱기담"))
        self.assertEqual(len(sozcukler("麦の種 호롱기담")), 2)


class BelgeBicimi(unittest.TestCase):
    def test_gidis_donus(self):
        ust = {"title": 'İki nokta: "tırnak" # diyez', "created": "2026-01-02", "anahtar": ["a, b", "c"], "sayi": 4, "yalin": "true", "ad": "su-deposu"}
        b = Belge.coz(Belge(ust, "# Başlık\n\nmetin\n").metin())
        self.assertEqual(b.ust, ust)
        self.assertEqual(b.govde, "# Başlık\n\nmetin\n")

    def test_elle_yazilmis_ve_bozuk_ust_bilgi(self):
        self.assertEqual(Belge.coz("---\netiket: [a, 'b c']\n---\nx").ust, {"etiket": ["a", "b c"]})
        self.assertEqual(Belge.coz("---\nyarım: 1\nmetin").ust, {})
        self.assertEqual(Belge.coz("a\r\nb").govde, "a\nb")

    def test_bolumler(self):
        b = Belge({}, "# T\n\n## Bir\n\n1\n\n## İki\n\n2\n")
        self.assertEqual((b.bolum("bir"), b.bolum("yok", "IKI"), b.bolum("yok")), ("1", "2", ""))
        b.bolum_koy("Bir", "yeni")
        b.bolum_koy("Üç", "3")
        self.assertEqual(b.govde, "# T\n\n## Bir\n\nyeni\n\n## İki\n\n2\n\n## Üç\n\n3\n")

    def test_baglar(self):
        b = Belge({}, "bkz. [[notlar/eski-kayit|eski]]\n\n## Bağlar\n\n" + bag_satiri("dayanir", "k-1", "ölçüm  orada") + "\n- ilgili [[k-2]]\n")
        self.assertEqual(b.baglar(), [("dayanir", "k-1", "ölçüm orada"), ("ilgili", "k-2", "")])
        self.assertEqual(b.baglantilar(), ["eski-kayit", "k-1", "k-2"])


class Gizlilik(unittest.TestCase):
    def test_sirlar_yakalanir(self):
        for ornek in (
            "sk-ant-" + "x9Y8" * 7, "bak ghp_" + "Ab12" * 9, "AKIA" + "Z9Y8" * 4, "glpat-" + "a1B2c3" * 4, "SES_API_KEY=" + "0f1e2d" * 4,
            'şifre: "Kedi2026!"', "Parola: Deneme12", "pwd=abc123", "mysql://ali:cokgizli9@sunucu/vt", "Authorization: Bearer " + "q1w2e3r4" * 4,
            "eyJ" + "a1" * 8 + "." + "b2" * 9 + "." + "c3" * 9, "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n", "123456789:AA" + "h1J2" * 9,
        ):
            self.assertTrue(sirlar(ornek), ornek)

    def test_siradan_metin_takilmaz(self):
        for temiz in (
            "Anahtar ortam değişkeninden okunur.", "token: 1500 civarı", "commit 4f1c" + "0a9b8c7d" * 4 + "12ab", "parola: en az on iki karakter",
            "parola: sha256 ile özetlenir", "`-----BEGIN PRIVATE KEY-----` satırı aranır", "ses eleven_multilingual_v2 stability 0.6",
            "kimlik: 2026-12-07-uzun-bir-kayit-adi-a1b2", "https://ornek.com/a?b=c1d2e3f4",
        ):
            self.assertEqual(sirlar(temiz), [], temiz)

    def test_saglama_hesaplari(self):
        self.assertTrue(tc_mi("10000000146"))
        self.assertFalse(tc_mi("10000000147"))
        self.assertTrue(iban_mi("TR33 0006 1005 1978 6457 8413 26"))
        self.assertFalse(iban_mi("TR330006100519786457841327"))
        self.assertTrue(kart_mi("4242 4242 4242 4242"))

    def test_kisisel_veri(self):
        turler = lambda m: [t for _, t, _ in kisisel(m)]  # noqa: E731
        self.assertEqual(turler("no 10000000146, hesap TR330006100519786457841326"), ["tc", "iban"])
        self.assertEqual(turler("kart 4242-4242-4242-4242"), ["kart"])
        self.assertEqual(turler("ara: 0532 000 00 00 ya da a.b@ornek.com"), ["telefon", "eposta"])
        self.assertEqual(turler("git@github.com:kisi/repo.git, 12345678901, süre 1734771234567"), [])

    def test_deger_iletide_gecmez_uyari_ayari_uygulanir(self):
        with self.assertRaises(GizliVeri) as h:
            denetle("iyi\nno 10000000146", {"tc": "engelle"})
        self.assertNotIn("10000000146", str(h.exception))
        self.assertIn("2. satırda", str(h.exception))
        self.assertEqual(len(denetle("a.b@ornek.com 10000000146", {"eposta": "uyar", "tc": "kapali"})), 1)


class DepoYazma(Zemin):
    def test_tek_commit_ve_klasor_ozeti(self):
        sha, _ = self.depo.yaz({"notlar/su.md": "---\ntitle: Su notu\n---\n\nİlk cümle.\n"}, "deneme")
        self.assertEqual(sha, git(self.depo.kok, "rev-parse", "HEAD"))
        self.assertEqual(set(git(self.depo.kok, "show", "--format=", "--name-only").split()), {"notlar/su.md", "notlar/INDEX.md", "INDEX.md"} & set(git(self.depo.kok, "show", "--format=", "--name-only").split()))
        self.assertIn("- [[su]] — Su notu · İlk cümle.", self.dosya("notlar/INDEX.md"))
        self.assertEqual(git(self.depo.kok, "status", "--porcelain"), "")

    def test_ozetin_ustune_yazilan_korunur(self):
        d = self.depo.kok / "notlar" / OZET
        d.write_text(self.dosya("notlar/INDEX.md").replace(OZET_CIZGISI, "Elle yazdım.\n\n" + OZET_CIZGISI), encoding="utf-8")
        self.depo.yaz({"notlar/a.md": "x"}, "m")
        self.assertIn("Elle yazdım.", d.read_text(encoding="utf-8"))
        self.assertIn("[[a]]", d.read_text(encoding="utf-8"))
        self.assertEqual(d.read_text(encoding="utf-8").count(OZET_CIZGISI), 1)

    def test_yasak_yollar(self):
        for yol in ("../a.md", "/tmp/a.md", "C:\\a.md", "notlar/../../a.md", ".git/config", ".sinaps/a.md", "kisisel/a.md", ""):
            with self.assertRaises(YolYasak, msg=yol):
                self.depo.yaz({yol: "x"}, "m")

    def test_kisayoldan_disari_yazilmaz_ve_okunmaz(self):
        disari = self.yer / "disari"
        disari.mkdir()
        (disari / "gizli.md").write_text("zürafa sırrı")
        try:
            (self.depo.kok / "notlar" / "kacis").symlink_to(disari)
        except OSError:
            self.skipTest("bu sistemde kısayol açma izni yok")
        with self.assertRaises(YolYasak):
            self.depo.yaz({"notlar/kacis/a.md": "x"}, "m")
        self.assertEqual([p.name for p in disari.iterdir()], ["gizli.md"])
        self.assertIn("Sonuç yok", self.arac("ara", sorgu="zürafa")[0])

    def test_biri_takilirsa_hicbiri_yazilmaz(self):
        with self.assertRaises(GizliVeri):
            self.depo.yaz({"notlar/iyi.md": "a", "notlar/kotu.md": "TC 10000000146"}, "m")
        self.assertFalse(self.depo.var("notlar/iyi.md"))

    def test_var_olanin_uzerine_yeni_yazilmaz(self):
        self.depo.yaz({"notlar/a.md": "1"}, "m")
        with self.assertRaises(DepoHatasi):
            self.depo.yaz({"notlar/a.md": "2"}, "m", yeni=("notlar/a.md",))
        self.assertEqual(self.dosya("notlar/a.md"), "1\n")

    def test_kullanicinin_kendi_notu_kaydedilmez(self):
        (self.depo.kok / "notlar" / "benim.md").write_text("taslak")
        self.depo.yaz({"kararlar/a.md": "x"}, "m")
        self.assertIn("notlar/benim.md", git(self.depo.kok, "status", "--porcelain", "-uall"))

    def test_yeni_sema_salt_okunur(self):
        (self.depo.kok / "sinaps.json").write_text('{"sema": 99}')
        self.depo.ayari_yukle()
        with self.assertRaises(DepoHatasi):
            self.depo.yaz({"notlar/a.md": "x"}, "m")

    def test_kilit_beklenir(self):
        with self.depo.sira(), self.assertRaises(DepoHatasi):
            with Depo(self.depo.kok).sira(bekle=0.1):
                pass
        with self.depo.sira(), self.depo.sira():  # aynı işin içinde yeniden istenebilir
            pass
        self.depo.yaz({"notlar/a.md": "x"}, "m")

    @unittest.skipIf(os.name == "nt", "Windows'ta grup ve diğer izinleri yoktur; klasör kullanıcının profilindedir")
    def test_yerel_dosyalar_yalniz_kullaniciya_acik(self):
        self.arac("ara", sorgu="su")
        self.assertEqual((self.depo.kok / f".sinaps/{DOSYA}").stat().st_mode & 0o077, 0)
        self.assertEqual((self.depo.kok / ".sinaps").stat().st_mode & 0o077, 0)


class Adresler(unittest.TestCase):
    def test_ayni_repo_tek_anahtar(self):
        for a in ("git@github.com:Kisi/Repo.git", "https://github.com/kisi/repo", "ssh://git@github.com:22/kisi/repo.git/", "https://u:p@github.com/kisi/repo.git"):
            self.assertEqual(uzak_anahtari(a), "github.com/kisi/repo", a)
        self.assertEqual(uzak_anahtari(""), "")

    def test_paroladan_arindirma(self):
        self.assertEqual(adressiz("fatal: https://ali:gizli@x.com/r"), "fatal: https://x.com/r")
