import json

from tests.ortak import GEREKCE, SOZCUK, Zemin

from sinaps import harita, kayit, saglik
from sinaps.indeks import DOSYA, Indeks
from sinaps.kayit import KayitHatasi


class Arama(Zemin):
    def ara(self, sorgu, **ek):
        with Indeks(self.depo) as ind:
            return ind.ara(sorgu, **ek)

    def test_ek_anahtar_ve_yazim_hatasi(self):
        k = self.yaz()
        self.yaz("Toplantılar salı günü yapılır", "Herkesin boş olduğu tek gün salı; cuma denenmişti olmadı.", ["takvim", "meeting"])
        for sorgu in ("faturaları sayaçlardan hesaplamak", "meter", "faturra hesabı"):
            self.assertEqual(self.ara(sorgu)[0]["kimlik"], k["kimlik"], sorgu)

    def test_alakasiz_sorgu_bos(self):
        self.yaz()
        self.assertEqual(self.ara("menemen pişirmek"), [])
        self.assertEqual(self.ara("ve bu ne"), [])

    def test_ozel_klasor_aranmaz(self):
        (self.depo.kok / "kisisel" / "g.md").write_text("menemen tarifi")
        self.assertEqual(self.ara("menemen"), [])

    def test_disaridan_degisiklik_izlenir(self):
        d = self.depo.kok / "notlar" / "h.md"
        d.write_text("kaplumbağa")
        self.assertTrue(self.ara("kaplumbağa"))
        d.write_text("tavşan koşar")
        self.assertFalse(self.ara("kaplumbağa"))
        self.assertTrue(self.ara("tavşan"))
        d.unlink()
        self.assertFalse(self.ara("tavşan"))

    def test_bozuk_indeks_kendini_kurar(self):
        self.yaz()
        (self.depo.kok / f".sinaps/{DOSYA}").write_bytes(b"bozuk" * 500)
        self.assertTrue(self.ara("fatura"))

    def test_kapsam_cok_tutan_sorguda_yuksek(self):
        self.yaz()
        self.assertGreater(self.ara("fatura sayaç")[0]["kapsam"], self.ara("fatura uzaylı gemisi motoru")[0]["kapsam"])


class Kayitlar(Zemin):
    def test_eksik_kayit_reddedilir(self):
        for ek in ({"baslik": "kısa"}, {"gerekce": "öyle"}, {"anahtar": ["tek"]}, {"yerini_aldigi": ["yok"]}, {"baglar": [{"kimlik": "yok", "neden": "uzun neden"}]}):
            with self.assertRaises(KayitHatasi, msg=str(ek)):
                self.yaz(**ek)

    def test_proje_kaydi_ve_ayni_baslik(self):
        k = self.yaz(proje="defter")
        self.assertTrue(k["dosya"].startswith("projeler/defter/kararlar/"))
        self.assertTrue(self.depo.var("projeler/defter/DURUM.md"))
        self.assertIn(GEREKCE, self.dosya(k["dosya"]))
        self.assertFalse(self.yaz("FATURA sayaç kaydından hesaplanır", proje="defter")["yeni"])
        self.assertTrue(self.yaz(tur="ders")["dosya"].startswith("notlar/dersler/"))

    def test_eskiyen_silinmez_yenisine_baglanir(self):
        eski = self.yaz("Fatura elle hesaplanır")
        yeni = self.yaz(yerini_aldigi=[eski["kimlik"]])
        b = self.depo.oku(eski["dosya"])
        self.assertEqual((b.ust["durum"], b.ust["yerine"]), ("gecersiz", yeni["kimlik"]))
        self.assertIn(GEREKCE, b.govde)
        self.assertNotIn(eski["kimlik"], self.arac("ara", sorgu="fatura")[0])
        hepsi = self.arac("ara", sorgu="fatura", gecersizler=True)[0]
        self.assertLess(hepsi.index(yeni["kimlik"]), hepsi.index("GEÇERSİZ"))

    def test_gecersiz_araci(self):
        k = self.yaz()
        with self.assertRaises(KayitHatasi):
            kayit.gecersiz(self.depo, k["kimlik"])
        self.assertTrue(kayit.gecersiz(self.depo, k["kimlik"], neden="Sayaç sistemi kaldırıldı")["degisti"])
        self.assertFalse(kayit.gecersiz(self.depo, k["kimlik"], neden="Sayaç sistemi kaldırıldı")["degisti"])

    def test_yakin_kayit_onerilir_ama_kendiliginden_baglanmaz(self):
        a = self.yaz()
        b = self.yaz("Fatura itirazı sayaç kaydıyla yanıtlanır", anahtar=["itiraz", "sayaç", "fatura"])
        self.assertEqual(b["yakin"][0]["kimlik"], a["kimlik"])
        self.assertNotIn("## Bağlar", self.dosya(b["dosya"]))

    def test_kisisel_veri_uyarisi(self):
        self.assertIn("e-posta", self.yaz(gerekce=GEREKCE + " Sorumlu: a.b@ornek.com")["uyarilar"][0])


class Baglar(Zemin):
    def setUp(self):
        super().setUp()
        self.a = self.yaz()
        self.b = self.yaz("Toplantılar salı günü yapılır", "Herkesin boş olduğu tek gün salı; cuma denenmişti olmadı.", ["takvim", "meeting"])

    def komsu(self, k):
        with Indeks(self.depo) as ind:
            return [(x["kimlik"], x["iliski"], x["aciklama"]) for x in ind.komsular(ind.bul(k["kimlik"]))]

    def test_bag_iki_yonden_izlenir_ve_obsidian_bicimindedir(self):
        kayit.bagla(self.depo, self.b["kimlik"], self.a["kimlik"], "dayanir", "fatura günü salıya denk geliyor")
        self.assertIn(f"- dayanır [[{self.a['kimlik']}]] — fatura günü", self.dosya(self.b["dosya"]))
        self.assertEqual(self.komsu(self.a), [(self.b["kimlik"], "dayanir", "fatura günü salıya denk geliyor")])
        self.assertEqual(self.komsu(self.b)[0][0], self.a["kimlik"])
        self.assertIn("↳ dayanır (fatura günü", self.arac("ara", sorgu="toplantı takvim")[0])

    def test_ayni_hedefe_ikinci_bag_gunceller(self):
        for tur, neden in (("ilgili", "ilk yazılan neden"), ("celisir", "ikinci yazılan neden")):
            kayit.bagla(self.depo, self.a["kimlik"], self.b["kimlik"], tur, neden)
        self.assertEqual(self.komsu(self.a), [(self.b["kimlik"], "celisir", "ikinci yazılan neden")])

    def test_gecersiz_komsu_yerine_yenisi_gelir(self):
        kayit.bagla(self.depo, self.b["kimlik"], self.a["kimlik"], "dayanir", "fatura günü salıya denk geliyor")
        yeni = self.yaz("Fatura uzaktan okumayla kesilir", yerini_aldigi=[self.a["kimlik"]])
        self.assertEqual(self.komsu(self.b)[0][0], yeni["kimlik"])

    def test_hatali_baglar(self):
        for girdi in ((self.a, self.a, "ilgili", "uzun bir neden"), (self.a, self.b, "sevgili", "uzun bir neden"), (self.a, self.b, "ilgili", "yok")):
            with self.assertRaises(KayitHatasi):
                kayit.bagla(self.depo, girdi[0]["kimlik"], girdi[1]["kimlik"], *girdi[2:])

    def test_harita(self):
        kayit.bagla(self.depo, self.b["kimlik"], self.a["kimlik"], "dayanir", "fatura günü salıya denk geliyor")
        self.yaz("</script><script>alert(1)</script> başlığı kaçışlanır")
        v = harita.veri(self.depo)
        self.assertEqual(len(v["kayitlar"]), 3)
        self.assertIn(["kesin", "dayanır: fatura günü salıya denk geliyor"], [b[2:] for b in v["baglar"]])
        sayfa = harita.ciz(self.depo).read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", sayfa)
        self.assertNotIn("__VERI__", sayfa)
        self.assertIn("default-src 'none'", sayfa)
        self.assertNotRegex(sayfa, r"(src|href)=[\"']?https?:")

    def test_saglik(self):
        s = saglik.olc(self.depo)
        self.assertEqual((s["sayilar"]["karar"], s["bulunabilirlik"]["ilk_ucte"], s["baglar"]["bagsiz_kayit"], len(s["uyarilar"])), (2, 2, 2, 1))
        self.assertIn("kopyası yok", s["uyarilar"][0])
