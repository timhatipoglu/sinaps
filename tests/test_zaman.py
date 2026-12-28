"""Zaman çizelgesi, haftalık gözden geçirme, toplu okuma ve araç ipuçları."""

from sinaps import mcp, zaman
from sinaps.oturum import Oturum, acilis, kapat

from .ortak import Zemin

TAKVIM = ["takvim", "meeting"]


class Zaman(Zemin):
    def eskit(self, k, gun="2020-01-01"):
        yol = self.depo.kok / k["dosya"]
        metin = yol.read_text(encoding="utf-8").split("\n")
        yol.write_text("\n".join(f"{s.split(':')[0]}: {gun}" if s.startswith(("created: ", "updated: ")) else s for s in metin), encoding="utf-8")

    def test_yalniz_istenen_gunler_ve_proje(self):
        eski, a, b = self.yaz(), self.yaz("Toplantılar salı günü yapılır", anahtar=TAKVIM, proje="defter"), self.yaz("Yazıcı alt katta duruyor", anahtar=TAKVIM)
        self.eskit(eski)
        m = zaman.son_gunler(self.depo)
        self.assertNotIn(eski["kimlik"], m)
        self.assertIn(a["kimlik"], m)
        self.assertIn("## defter: 0 oturum, 1 karar, 0 ders", m)
        self.assertNotIn(b["kimlik"], zaman.son_gunler(self.depo, proje="defter"))
        self.assertIn(eski["kimlik"], zaman.son_gunler(self.depo, gun=36600))
        self.eskit(a), self.eskit(b)
        self.assertIn("kayıt yok", zaman.son_gunler(self.depo))

    def test_kaydin_oncesi_ve_sonrasi(self):
        k = [self.yaz(b, anahtar=TAKVIM) for b in ("Toplantılar salı günü yapılır", "Yazıcı alt katta duruyor", "Anahtar kapıcıda bırakılır")]
        for kayit_, gun in zip(k, ("2020-01-01", "2020-01-02", "2020-01-03")):
            self.eskit(kayit_, gun)
        once, sonra = self.arac("zaman", kimlik=k[1]["kimlik"])[0].split("Bu kayıt:")
        self.assertIn(k[0]["kimlik"], once)
        self.assertIn(k[2]["kimlik"], sonra)
        self.assertTrue(self.arac("zaman", kimlik="yok")[1])

    def test_gozden_gecirme(self):
        a = self.yaz("Fatura her ay 5 gün içinde gönderilir")
        self.yaz("Fatura her ay 10 gün içinde gönderilir")
        r = str(self.calisma())
        o = Oturum.ac(self.depo, r, "deneme")
        kapat(self.depo, o.kimlik, "Sayaç kayıtları okundu ve fatura tablosu yeniden kuruldu.", "Tablonun toplam satırı eklenecek")
        t = Oturum.ac(self.depo, r, "deneme")
        kapat(self.depo, t.kimlik, "Otomatik taslak: kayıt bırakılmadı. Değişenler: ana.py", "—", taslak=True)
        once = self.dosya(a["dosya"])
        m, hata = self.arac("gozden_gecir")
        self.assertFalse(hata)
        for beklenen in ("2 oturum", "Tablonun toplam satırı", "kapanan oturum:** 1", "**benzer (1):**", "sayılar farklı", a["kimlik"]):
            self.assertIn(beklenen, m)
        self.assertEqual(self.dosya(a["dosya"]), once)

    def test_duran_proje_soylenir(self):
        o = Oturum.ac(self.depo, str(self.calisma()), "deneme")
        s = kapat(self.depo, o.kimlik, "Sayaç kayıtları okundu ve fatura tablosu yeniden kuruldu.", "Tablonun toplam satırı eklenecek")
        self.eskit({"dosya": s["kayit"]})
        self.assertIn("gündür çalışılmadı", zaman.gozden_gecir(self.depo))

    def test_siniri_asmaz_ve_soyler(self):
        for i in range(12):
            self.yaz(f"{i} numaralı dolap " + "uzunca anlatılan bir düzenle " * 6 + "kullanılır", anahtar=TAKVIM)
        eski, zaman.SINIR = zaman.SINIR, 1500
        self.addCleanup(setattr, zaman, "SINIR", eski)
        for m in (zaman.son_gunler(self.depo, n=20), zaman.gozden_gecir(self.depo, n=10)):
            self.assertLess(len(m), 1900)
            self.assertIn("satır sığmadı", m)
        self.assertIn("## Şimdi", m)

    def test_hatirlatma_gunde_bir_gozden_gecirince_susar(self):
        self.assertEqual(zaman.hatirlat(self.depo, 5), "")
        self.assertIn("hiç gözden geçirilmedi", zaman.hatirlat(self.depo, 40))
        self.assertEqual(zaman.hatirlat(self.depo, 40), "")
        self.depo.yerel("gozden-gecirme-hatirlatma").write_text("2020-01-01")
        self.depo.yerel("gozden-gecirme").write_text("2020-01-01")
        self.assertIn("2020-01-01", zaman.hatirlat(self.depo, 40))
        self.depo.yerel("gozden-gecirme-hatirlatma").unlink()
        zaman.gozden_gecir(self.depo)
        self.assertEqual(zaman.hatirlat(self.depo, 40), "")

    def test_az_kayitli_kasada_acilis_hatirlatmaz(self):
        self.yaz()
        self.assertNotIn("gozden_gecir", acilis(self.depo, Oturum.ac(self.depo, str(self.calisma()), "deneme")))


class TopluOkuma(Zemin):
    def test_birden_cok_kayit_ayni_sinirda(self):
        a = self.yaz(gerekce="Sayaç okuma kuralı uzundur. " * 400)
        b = self.yaz("Toplantılar salı günü yapılır", anahtar=TAKVIM)
        m, hata = self.arac("oku", kimlikler=[a["kimlik"], b["kimlik"], "yok"])
        self.assertFalse(hata)
        self.assertIn("karakter daha var", m)
        self.assertIn("Toplantılar salı günü yapılır", m)
        self.assertIn("Böyle bir kayıt yok", m)
        self.assertLess(len(m), mcp.OKU_SINIRI + 800)
        self.assertTrue(self.arac("oku")[1])


class Ipuclari(Zemin):
    def test_yazan_arac_salt_okunur_gorunmez(self):
        okur = {a["name"] for a in mcp.ARACLAR if a["annotations"]["readOnlyHint"]}
        self.assertEqual(okur, {"ara", "oku", "zaman", "gozden_gecir"})
        self.assertEqual([a["name"] for a in mcp.ARACLAR if a["annotations"]["destructiveHint"]], ["geri_al"])
