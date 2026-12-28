"""Uç durumlar: proje sınırı, paralel yazma, bozuk ya da elle açılmış belgeler, iki ayar dosyası."""

import json
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import PurePosixPath
from unittest import mock

from sinaps import esitle, kayit, saglik, zaman
from sinaps.belge import Belge
from sinaps.depo import Depo, degistir
from sinaps.indeks import DOSYA
from sinaps.kurulum import Kurulum, sorunlar
from sinaps.oturum import Oturum, acilis, eskileri_sil, kapat

from .ortak import BETIK, Zemin, git

OZET = "Sayaç kayıtları okundu ve fatura tablosu yeniden kuruldu."
TAKVIM = ["takvim", "meeting"]


def kosu(kod: str, *arg) -> subprocess.Popen:
    """Ayrı süreçte çalışan ikinci bir asistan."""
    bas = f"import sys; sys.path.insert(0, {str(BETIK.parent)!r})\n"
    return subprocess.Popen([sys.executable, "-B", "-c", bas + kod, *map(str, arg)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


class ProjeSiniri(Zemin):
    def setUp(self):
        super().setUp()
        self.defter = str(self.calisma("defter"))
        self.benim = self.yaz(proje="defter")
        self.oteki = self.yaz("Toplantılar salı günü yapılır", anahtar=TAKVIM, proje="ajanda")

    def test_taninmayan_klasor_oteki_projeleri_gostermez(self):
        bos = self.yer / "bos"
        bos.mkdir()
        for arac in ("zaman", "denetle"):
            m, hata = self.arac(arac, cwd=str(bos))
            self.assertTrue(hata)
            self.assertIn("bir projeye bağlı değil", m)
        self.assertIn(self.oteki["kimlik"], self.arac("zaman")[0])

    def test_baska_projenin_kaydi_soylenir_gosterilmez(self):
        m, hata = self.arac("zaman", cwd=self.defter, kimlik=self.oteki["kimlik"])
        self.assertTrue(hata)
        self.assertIn("ajanda projesinde", m)
        self.assertNotIn("Toplantılar", m)
        self.assertFalse(self.arac("zaman", kimlik=self.oteki["kimlik"])[1])

    def test_yol_kesin_eslesir(self):
        yollar = ["projeler/defter/DURUM.md", "projeler/ajanda/DURUM.md"]
        m = self.arac("oku", kimlikler=yollar)[0]
        for y in yollar:
            self.assertIn("dosya: " + y, m)
        self.assertTrue(self.arac("oku", kimlik="projeler/yok/DURUM.md")[1])
        self.assertTrue(self.arac("oku", kimlik="projeler/ajanda/kararlar/" + self.benim["kimlik"])[1])
        for k in (str(self.depo.kok / self.benim["dosya"]), self.benim["dosya"].replace("/", "\\"), f"[[{self.benim['kimlik']}|ad]]"):
            self.assertIn("dosya: " + self.benim["dosya"], self.arac("oku", kimlik=k)[0])

    def test_fazla_kimlik_sessizce_atilmaz(self):
        m = self.arac("oku", kimlikler=[f"yok-{i}" for i in range(7)])[0]
        self.assertIn("Okunmayanlar: yok-5, yok-6", m)


    def test_arama_kapsami(self):
        genel = self.yaz("Toplantılar için oda ayırtılır", anahtar=TAKVIM)
        baska = self.yaz("Toplantılar defterde ayrıca tutulur", anahtar=TAKVIM, proje="defter")
        kayit.bagla(self.depo, baska["kimlik"], self.oteki["kimlik"], "ilgili", "aynı günü anlatıyorlar")
        hepsi = self.arac("ara", sorgu="toplantılar", cwd=self.defter)[0]
        self.assertIn("[karar · ajanda] Toplantılar salı", hepsi)
        dar = self.arac("ara", sorgu="toplantılar", cwd=self.defter, yalniz_proje=True)[0]
        self.assertNotIn(self.oteki["kimlik"], dar)
        self.assertIn(genel["kimlik"], dar)
        self.assertIn(baska["kimlik"], dar)
        self.assertTrue(self.arac("ara", sorgu="toplantılar", yalniz_proje=True)[1])
        self.assertTrue(self.arac("ara", sorgu="toplantılar", cwd=str(self.yer), yalniz_proje=True)[1])


class SiradakiIsler(Zemin):
    def ac(self, is_, **ek):
        o = Oturum.ac(self.depo, self.klasor, "deneme")
        return o.kimlik, kapat(self.depo, o.kimlik, OZET, is_, **ek)

    def setUp(self):
        super().setUp()
        self.klasor = str(self.calisma())

    def test_hicbiri_kaybolmaz_biten_duser(self):
        kimlikler = [self.ac(f"Dolap {i} boyanacak")[0] for i in range(7)]
        m = self.arac("gozden_gecir", n=10)[0]
        for i in range(7):
            self.assertIn(f"Dolap {i} boyanacak", m)
        self.assertIn("4 iş daha", self.arac("gozden_gecir")[0])
        self.assertIn("4 iş daha", acilis(self.depo, Oturum.ac(self.depo, self.klasor, "deneme")))
        _, s = self.ac("yok", biten=[kimlikler[0][:8], kimlikler[1], "deadbeef"])
        self.assertIn("Sırada böyle bir iş yok: deadbeef", s["uyarilar"])
        m = self.dosya("projeler/defter/DURUM.md")
        self.assertNotIn("Dolap 0", m)
        self.assertNotIn("Dolap 1", m)
        self.assertIn("Dolap 2", m)

    def test_uzun_suren_is_bittigi_hafta_gorunur(self):
        with mock.patch.object(Depo, "simdi", return_value=self.depo.simdi() - timedelta(days=10)):
            o = Oturum.ac(self.depo, self.klasor, "deneme")
        kapat(self.depo, o.kimlik, OZET, "Kapak hazırlanacak")
        m = zaman.gozden_gecir(self.depo)
        self.assertNotIn("gündür çalışılmadı", m)
        self.assertIn("**defter:** 1 oturum", m)

    def test_elle_acilmis_durum_belgesi_dusurmez(self):
        for ad, ust in (("eski", ""), ("bozuk", "created: dün\n")):
            (self.depo.kok / f"projeler/{ad}").mkdir(parents=True)
            (self.depo.kok / f"projeler/{ad}/DURUM.md").write_text(f"---\ntype: proje\nproje: {ad}\n{ust}---\n## Sırada\n\n- {ad} işi\n", encoding="utf-8")
        m = zaman.gozden_gecir(self.depo)
        self.assertIn("eski işi", m)
        self.assertIn("bozuk işi", m)


class ZamanSirasi(Zemin):
    def test_ayni_gunun_kararlari_yazilis_sirasinda(self):
        an = self.depo.simdi().replace(hour=9)
        kimlikler = []
        for i, b in enumerate(("Zeytin rengi seçildi", "Ambalaj için teklif istendi", "Masa taşındı")):
            with mock.patch.object(Depo, "simdi", return_value=an + timedelta(hours=i)):
                kimlikler.append(self.yaz(b, anahtar=TAKVIM)["kimlik"])
        once, sonra = self.arac("zaman", kimlik=kimlikler[1])[0].split("Bu kayıt:")
        self.assertIn(kimlikler[0], once)
        self.assertIn(kimlikler[2], sonra)

    def test_uzun_is_bittigi_gune_dizilir(self):
        klasor, simdi, kimlikler = str(self.calisma()), self.depo.simdi(), {}
        for ad, bas, son in (("uzun", 10, 0), ("dünkü", 1, 1), ("eski", 3, 3)):
            with mock.patch.object(Depo, "simdi", return_value=simdi - timedelta(days=bas, minutes=5)):
                o = Oturum.ac(self.depo, klasor, "deneme")
            with mock.patch.object(Depo, "simdi", return_value=simdi - timedelta(days=son)):
                kapat(self.depo, o.kimlik, f"{ad} iş. {OZET}", "yok")
            kimlikler[ad] = PurePosixPath(o.kayit_yolu()).stem
        m = zaman.son_gunler(self.depo)
        self.assertLess(m.index("uzun iş"), m.index("dünkü iş"))
        self.assertLess(m.index("dünkü iş"), m.index("eski iş"))
        once = self.arac("zaman", kimlik=kimlikler["uzun"])[0].split("Bu kayıt:")[0]
        self.assertIn(kimlikler["dünkü"], once)

    def test_gecersiz_karar_gecerli_gibi_yazilmaz(self):
        k = self.yaz()
        kayit.gecersiz(self.depo, k["kimlik"], neden="Sayaç söküldü, artık kullanılmıyor")
        self.assertIn("[karar, geçersiz]", zaman.gozden_gecir(self.depo))

    def test_hatirlatma_yedinci_gunde(self):
        for gun, beklenen in ((0, False), (6, False), (7, True), (30, True)):
            self.depo.yerel("gozden-gecirme-hatirlatma").unlink(missing_ok=True)
            self.depo.yerel("gozden-gecirme").write_text(f"{self.depo.simdi() - timedelta(days=gun):%Y-%m-%d}")
            self.assertEqual(bool(zaman.hatirlat(self.depo, 30)), beklenen, gun)
        self.depo.yerel("gozden-gecirme-hatirlatma").unlink()
        self.depo.yerel("gozden-gecirme").write_text("bozuk")
        self.assertIn("hiç", zaman.hatirlat(self.depo, 30))


class Paralel(Zemin):
    def test_on_asistan_ayni_anda_kapatir(self):
        klasor = str(self.calisma())
        kod = ("from sinaps.depo import Depo\nfrom sinaps.oturum import Oturum, kapat\nd=Depo(sys.argv[1])\no=Oturum.ac(d,sys.argv[2],'deneme')\n"
               f"kapat(d,o.kimlik,{OZET!r},'Paralel is '+sys.argv[3], kararlar=[{{'karar':'Dolap '+sys.argv[3]+' numaraya tasindi','neden':'Eski yeri nem aliyordu ve kapagi acilmiyordu.','anahtar':['dolap','nem']}}])")
        surecler = [kosu(kod, self.depo.kok, klasor, f"n{i}n") for i in range(10)]
        for s in surecler:
            self.assertEqual(s.wait(60), 0, s.communicate()[1])
            s.communicate()
        m = self.dosya("projeler/defter/DURUM.md")
        for i in range(10):
            self.assertIn(f"Paralel is n{i}n", m)
        self.assertEqual(len([y for y in (self.depo.kok / "projeler/defter/kararlar").iterdir() if y.name != "INDEX.md"]), 10)
        self.assertEqual(git(self.depo.kok, "status", "--porcelain"), "")

    def test_ayni_kayda_ayni_anda_bag(self):
        k = self.yaz()
        hedefler = [self.yaz(f"{i} numaralı dolap kilitli kalır", anahtar=TAKVIM)["kimlik"] for i in range(5)]
        kod = "from sinaps.depo import Depo\nfrom sinaps import kayit\nkayit.bagla(Depo(sys.argv[1]),sys.argv[2],sys.argv[3],'ilgili','birlikte okunmali')"
        surecler = [kosu(kod, self.depo.kok, k["kimlik"], h) for h in hedefler]
        for s in surecler:
            self.assertEqual(s.wait(60), 0, s.communicate()[1])
            s.communicate()
        self.assertEqual({h for _, h, _ in self.depo.oku(k["dosya"]).baglar()}, set(hedefler))

    def test_yazarken_olen_surec_kasayi_kilitlemez(self):
        s = kosu("import time\nfrom sinaps.depo import Depo\nwith Depo(sys.argv[1]).sira():\n print('tuttu', flush=True)\n time.sleep(60)", self.depo.kok)
        self.assertEqual(s.stdout.readline().strip(), "tuttu")
        s.kill()
        s.communicate()
        bas = time.monotonic()
        self.assertTrue(self.yaz()["yeni"])
        self.assertLess(time.monotonic() - bas, 5)

    def test_tutulan_dosya_yeniden_denenir(self):
        asil, sayac = os.replace, []

        def replace(a, b):
            sayac.append(1)
            if len(sayac) < 3:
                raise PermissionError(13, "tutuluyor")
            asil(a, b)

        hedef = self.yer / "a.md"
        with mock.patch("sinaps.depo.os.replace", replace), mock.patch("sinaps.depo._WINDOWS", True), mock.patch("sinaps.depo.time.sleep"):
            degistir(hedef, "x")
        self.assertEqual((hedef.read_text(), len(sayac)), ("x", 3))


class Guncelleme(Zemin):
    def test_eski_surumun_arama_dosyasi_ayri_kalir_sonra_silinir(self):
        eski = self.depo.yerel("indeks.db")
        eski.write_bytes(b"eski")
        self.yaz()
        eskileri_sil(self.depo)
        self.assertEqual(eski.read_bytes(), b"eski")
        os.utime(eski, (0, 0))
        eskileri_sil(self.depo)
        self.assertFalse(eski.exists())
        self.assertTrue(self.depo.yerel(DOSYA).exists())


class BelgeKenar(Zemin):
    def test_windows_isareti_ust_bilgiyi_gizlemez(self):
        self.assertEqual(Belge.coz("\ufeff---\r\ntitle: a\r\n---\r\nb").ust, {"title": "a"})

    def test_kod_blogundaki_baslik_bolmez(self):
        b = Belge({}, "## Bağlam\n\n```bash\n## yorum\nls\n```\nson\n\n## Bağlar\n\n- ilgili [[x]] — neden")
        self.assertEqual([a for a, _ in b.bolumler()], ["", "Bağlam", "Bağlar"])
        b.bolum_koy("Sırada", "iş")
        self.assertIn("```bash\n## yorum\nls\n```\nson", b.govde)
        self.assertEqual([a for a, _ in Belge({}, "## A\n```\n## B\nx").bolumler()], ["", "A", "B"])  # kapanmamış blok


class Baglanti(Zemin):
    def test_antigravity_iki_ayar_dosyasi(self):
        ev = self.yer / "ev2"
        dosyalar = [ev / ".gemini" / k / "mcp_config.json" for k in ("config", "antigravity")]
        for d in dosyalar:
            d.parent.mkdir(parents=True)
            d.write_text('{"mcpServers": {"baska": {}}}')
        self.assertIn("bağlı değil", sorunlar(self.depo.kok, ev)[0])
        k = Kurulum(ev, dis_komut=lambda k: "")
        k.kur(str(self.depo.kok), None, ("antigravity",))
        for d in dosyalar:
            self.assertEqual(set(json.loads(d.read_text())["mcpServers"]), {"baska", "sinaps"})
        self.assertEqual(sorunlar(self.depo.kok, ev), [])
        self.assertIn("başka bir kasaya", sorunlar(self.yer, ev)[0])
        k.kaldir()
        for d in dosyalar:
            self.assertEqual(set(json.loads(d.read_text())["mcpServers"]), {"baska"})

    def test_ozel_karakterli_kasa_yolu(self):
        ev, kasa = self.yer / "ev2", self.yer / "a $HOME `x` kasa"
        (ev / ".claude").mkdir(parents=True)
        Kurulum(ev, dis_komut=lambda k: "", bul=lambda a: "/x").kur(str(kasa), None, ("claude",))
        self.assertEqual(sorunlar(kasa, ev), [])
        komut = json.loads((ev / ".claude/settings.json").read_text())["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        s = subprocess.run(komut, shell=True, input=json.dumps({"session_id": "s", "cwd": str(self.yer)}), capture_output=True, encoding="utf-8")
        self.assertIn("sinaps açılış paketi", s.stdout, s.stderr)

    def test_gunluge_parola_yazilmaz(self):
        saglik.hata_yaz(self.depo, "eşitleme", "https://ali:cokgizli@x.com/r yok")
        self.assertNotIn("cokgizli", self.depo.yerel(saglik.GUNLUK).read_text(encoding="utf-8"))

    def test_dalda_olmayan_kasa_acikca_soylenir(self):
        git(self.depo.kok, "remote", "add", "origin", str(self.yer / "u.git"))
        git(self.depo.kok, "checkout", "-q", "--detach")
        self.assertIn("bir dalda değil", esitle.esitle(self.depo)["mesaj"])
