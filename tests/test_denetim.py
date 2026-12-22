"""Denetim (şüpheli kayıtları bulma) ve geri alma."""

import json
import unittest

from sinaps import denetim, geri, kayit
from sinaps.depo import DepoHatasi
from sinaps.oturum import Oturum, kapat

from .ortak import GEREKCE, SOZCUK, Zemin, git


class Denetim(Zemin):
    def bulgu(self, ad, **ek):
        return denetim.denetle(self.depo, **ek).get(ad, {"sayi": 0, "ornek": []})

    def test_temiz_kasa(self):
        self.yaz()
        self.assertEqual(denetim.denetle(self.depo)["bulgu_sayisi"], 0)

    def test_celisen_cift_biri_gecersiz_olunca_duser(self):
        a, b = self.yaz(), self.yaz("Toplantılar salı günü yapılır", anahtar=["takvim", "meeting"])
        kayit.bagla(self.depo, a["kimlik"], b["kimlik"], "celisir", "iki karar aynı günü istiyor")
        self.assertEqual(self.bulgu("celisen")["ornek"][0]["celistigi"]["kimlik"], b["kimlik"])
        kayit.gecersiz(self.depo, b["kimlik"], neden="toplantı kaldırıldı")
        self.assertEqual(self.bulgu("celisen")["sayi"], 0)

    def test_dayanagi_gecersiz_kalan(self):
        a, b = self.yaz(), self.yaz("Toplantılar salı günü yapılır", anahtar=["takvim", "meeting"])
        kayit.bagla(self.depo, b["kimlik"], a["kimlik"], "dayanir", "gün fatura gününe göre seçildi")
        kayit.gecersiz(self.depo, a["kimlik"], neden="fatura artık kesilmiyor")
        self.assertEqual(self.bulgu("dayanagi_gecersiz")["ornek"][0]["kayit"]["kimlik"], b["kimlik"])
        denetim.dogrula(self.depo, [b["kimlik"]])
        self.assertEqual(self.bulgu("dayanagi_gecersiz")["sayi"], 0)

    def test_yeni_dayanaga_baglanan_duser(self):
        a, b = self.yaz(), self.yaz("Toplantılar salı günü yapılır", anahtar=["takvim", "meeting"])
        kayit.bagla(self.depo, b["kimlik"], a["kimlik"], "dayanir", "gün fatura gününe göre seçildi")
        y = self.yaz("Fatura sözleşmedeki tutardan kesilir", yerini_aldigi=[a["kimlik"]])
        self.assertEqual(self.bulgu("dayanagi_gecersiz")["sayi"], 1)
        kayit.bagla(self.depo, b["kimlik"], y["kimlik"], "dayanir", "fatura günü değişmedi")
        self.assertEqual(self.bulgu("dayanagi_gecersiz")["sayi"], 0)

    def test_benzerler_farkiyla_gelir_baglaninca_duser(self):
        a = self.yaz("Fatura her ay 5 gün içinde gönderilir")
        b = self.yaz("Fatura her ay 10 gün içinde gönderilir")
        self.yaz("Toplantılar salı günü yapılır", anahtar=["takvim", "meeting"])
        s = self.bulgu("benzer")
        self.assertEqual((s["sayi"], s["ornek"][0]["fark"]), (1, "sayılar farklı"))
        kayit.bagla(self.depo, a["kimlik"], b["kimlik"], "ilgili", "ikisi ayrı müşteri türü için")
        self.assertEqual(self.bulgu("benzer")["sayi"], 0)

    def test_okunup_ayri_bulunan_cift_yeniden_sorulmaz(self):
        a, b = self.yaz("Fatura her ay 5 gün içinde gönderilir"), self.yaz("Fatura her ay 10 gün içinde gönderilir")
        denetim.dogrula(self.depo, [a["kimlik"]])
        self.assertEqual(self.bulgu("benzer")["sayi"], 1)
        denetim.dogrula(self.depo, [b["kimlik"]])
        self.assertEqual(self.bulgu("benzer")["sayi"], 0)
        self.yaz("Fatura her ay 15 gün içinde gönderilir")
        self.assertEqual(self.bulgu("benzer")["sayi"], 2)

    def test_olumsuzluk_farki(self):
        self.assertEqual(denetim._fark("Rapor pazartesi gönderilir", "Rapor pazartesi gönderilmez"), "biri olumlu, biri olumsuz")
        self.assertEqual(denetim._fark("Rapor pazartesi gönderilir", "Rapor pazartesi yazılır"), "")
        self.assertEqual(denetim._fark("Rapor pazartesi gönderilir", "Yazıcı alt katta, renkli baskı yok"), "")

    def test_dosyasi_kalmayan(self):
        r = self.calisma()
        (r / "alt").mkdir()
        (r / "alt/var.py").write_text("x")
        self.yaz(gerekce=GEREKCE + " `alt/var.py` ve `alt/yok.py` birlikte çalışır.", proje="defter")
        self.assertEqual(self.bulgu("dosyasi_yok", cwd=str(r / "alt"), proje="defter")["ornek"][0]["olmayan"], ["alt/yok.py"])
        self.assertEqual(self.bulgu("dosyasi_yok")["sayi"], 0)

    def test_eskiyen_dogrulaninca_duser(self):
        k = self.yaz()
        yol = self.depo.kok / k["dosya"]
        yol.write_text(yol.read_text(encoding="utf-8").replace("created: ", "created: 2020-01-01\neski: "), encoding="utf-8")
        self.assertEqual(self.bulgu("eskimis")["ornek"][0]["kimlik"], k["kimlik"])
        self.assertEqual(denetim.dogrula(self.depo, [k["kimlik"]])["dogrulandi"], [k["kimlik"]])
        self.assertEqual(self.bulgu("eskimis")["sayi"], 0)
        self.assertIsNone(denetim.dogrula(self.depo, [k["kimlik"]])["commit"])

    def test_kopuk_bag_ve_proje_suzgeci(self):
        k = self.yaz(proje="defter")
        yol = self.depo.kok / k["dosya"]
        yol.write_text(yol.read_text(encoding="utf-8") + "\n[[2020-01-01-olmayan-ab12]] [[elle not]]\n", encoding="utf-8")
        self.assertEqual([x["olmayan"] for x in self.bulgu("kopuk_bag")["ornek"]], ["2020-01-01-olmayan-ab12"])
        self.assertEqual(self.bulgu("kopuk_bag", proje="baska")["sayi"], 0)

    def test_arac(self):
        k = self.yaz()
        self.assertEqual(json.loads(self.arac("denetle")[0])["bakilan"], 1)
        self.assertEqual(json.loads(self.arac("denetle", dogrulanan=[k["kimlik"]])[0])["dogrulandi"], [k["kimlik"]])
        self.assertTrue(self.arac("denetle", dogrulanan=["yok"])[1])


class GeriAlma(Zemin):
    def test_yeni_kayit_kalkar_gecmiste_durur_ve_geri_gelir(self):
        k = self.yaz()
        s = geri.geri_al(self.depo, k["commit"])
        self.assertEqual(s["kaldirilan"], [k["dosya"]])
        self.assertFalse(self.depo.var(k["dosya"]))
        self.assertNotIn(k["kimlik"], self.dosya("kararlar/INDEX.md"))
        self.assertIn("Sonuç yok", self.arac("ara", sorgu="fatura sayaç")[0])
        self.assertEqual(git(self.depo.kok, "status", "--porcelain"), "")
        geri.geri_al(self.depo, s["commit"])
        self.assertTrue(self.depo.var(k["dosya"]))

    def test_gecersiz_sayilan_ve_yerini_alan_birlikte_doner(self):
        a = self.yaz()
        once = self.dosya(a["dosya"])
        b = self.yaz("Fatura sözleşmedeki tutardan kesilir", yerini_aldigi=[a["kimlik"]])
        self.assertNotEqual(self.dosya(a["dosya"]), once)
        geri.geri_al(self.depo, b["commit"])
        self.assertEqual(self.dosya(a["dosya"]), once)
        self.assertFalse(self.depo.var(b["dosya"]))

    def test_sonradan_degisene_dokunmaz(self):
        a, b = self.yaz(), self.yaz("Toplantılar salı günü yapılır", anahtar=["takvim", "meeting"])
        kayit.bagla(self.depo, a["kimlik"], b["kimlik"], "ilgili", "aynı takvime bağlı")
        with self.assertRaisesRegex(DepoHatasi, "sonradan değişmiş"):
            geri.geri_al(self.depo, a["commit"])
        with self.assertRaisesRegex(DepoHatasi, "başka belgeler gösteriyor"):
            geri.geri_al(self.depo, b["commit"])
        self.assertTrue(self.depo.var(a["dosya"]) and self.depo.var(b["dosya"]))

    def test_yalniz_kendi_yazdigini_alir(self):
        self.yaz()
        kok = self.depo.kok
        (kok / "notlar/benim.md").write_text("elle\n")
        git(kok, "add", "notlar/benim.md")
        git(kok, "-c", "user.name=d", "-c", "user.email=d@d", "commit", "-qm", "elle yazdım")
        kurulum = git(kok, "rev-list", "--max-parents=0", "HEAD")
        for commit in (git(kok, "rev-parse", "HEAD"), kurulum, "abcdef1", "HEAD", "--all", ""):
            with self.assertRaises(DepoHatasi, msg=commit):
                geri.geri_al(self.depo, commit)
        self.assertTrue((kok / "notlar/benim.md").exists())

    def test_geri_alinan_karar_ayni_oturumda_yeniden_yazilir(self):
        o = Oturum.ac(self.depo, str(self.calisma()), "deneme")
        karar = [{"karar": "Fatura sayaç kaydından hesaplanır", "neden": GEREKCE, "anahtar": SOZCUK}]
        kapat(self.depo, o.kimlik, "Fatura hesabı sayaç kaydına bağlandı ve denendi.", "yok", kararlar=karar)
        for y in geri.yazilanlar(self.depo)[:2]:  # önce oturum, sonra karar
            geri.geri_al(self.depo, y["commit"])
        s = kapat(self.depo, o.kimlik, "Fatura hesabı sayaç kaydına bağlandı ve denendi.", "yok", kararlar=karar)
        kimlik = self.dosya(s["kayit"]).split("[[")[1].split("]]")[0]
        self.assertIn(kimlik, self.arac("ara", sorgu="fatura sayaç", tur="karar")[0])

    def test_arac_listeler_ve_alir(self):
        k = self.yaz()
        y = json.loads(self.arac("geri_al")[0])["yazilanlar"]
        self.assertEqual(len(y), 1)
        self.assertTrue(k["commit"].startswith(y[0]["commit"]))
        self.assertFalse(self.arac("geri_al", commit=y[0]["commit"])[1])


if __name__ == "__main__":
    unittest.main()
