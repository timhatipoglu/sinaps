import json
import os
import time
from datetime import datetime, timezone

from tests.ortak import GEREKCE, SOZCUK, Zemin, git

from sinaps.depo import Depo
from sinaps.indeks import Indeks
from sinaps.oturum import Oturum, OturumHatasi, acilis, kapat, projeyi_bul

ANLATIM = "sayac.py eklendi; faturayı sayaç kaydından hesaplıyor ve elle sınandı."


class Proje(Zemin):
    def test_bulma(self):
        r = self.calisma("defter", "git@github.com:kisi/Defter.git")
        self.assertEqual(projeyi_bul(self.depo, r)[:2], ("defter", True))
        self.assertIsNone(projeyi_bul(self.depo, self.depo.kok)[0])
        self.assertIsNone(projeyi_bul(self.depo, self.yer)[0])
        (self.depo.kok / "projeler/x/alt").mkdir(parents=True)
        self.assertEqual(projeyi_bul(self.depo, self.depo.kok / "projeler/x/alt")[0], "x")

    def test_ek_calisma_agaci_asil_repoya_sayilir(self):
        r = self.calisma()
        git(r, "worktree", "add", "-q", str(self.yer / "agac"), "-b", "yan")
        self.assertEqual(projeyi_bul(self.depo, self.yer / "agac")[0], "defter")


class Omur(Zemin):
    def ac(self, r, istemci="claude-code", **ek):
        return Oturum.ac(self.depo, str(r), istemci, **ek)

    def test_iki_asistan_iki_bilgisayar(self):
        r = self.calisma("defter", "https://github.com/kisi/defter")
        o = self.ac(r)
        self.assertIn("ilk kayıtta açılacak", acilis(self.depo, o))
        (r / "sayac.py").write_text("x")
        (r / "ana.py").write_text("y")
        s = kapat(self.depo, o.kimlik, ANLATIM, "İtiraz ekranını yaz", durum="Hesap çalışıyor.", takilan="Eski sayaçlar okunmuyor",
                  kararlar=[{"karar": "Fatura sayaç kaydından hesaplanır", "neden": GEREKCE, "anahtar": SOZCUK}],
                  dersler=[{"ders": "Sayaç her ay sıfırlanır, farkı al", "baglam": GEREKCE, "anahtar": SOZCUK, "kapsam": "genel"}])
        self.assertEqual((s["proje"], s["degisen_dosya"]), ("defter", 2))
        self.assertEqual(git(self.depo.kok, "status", "--porcelain"), "")
        self.assertEqual(Depo(self.depo.kok).ayar["repolar"], {"github.com/kisi/defter": "defter"})

        git(self.yer, "clone", "-q", str(r), "baska/ad")
        git(self.yer / "baska/ad", "remote", "set-url", "origin", "git@github.com:kisi/defter.git")
        p = acilis(self.depo, self.ac(self.yer / "baska/ad", "codex"))
        for beklenen in ("## Proje: defter", "Hesap çalışıyor.", "İtiraz ekranını yaz", "claude-code", "Eski sayaçlar okunmuyor", "Fatura sayaç kaydından", "(genel) Sayaç her ay"):
            self.assertIn(beklenen, p)

    def test_tekrar_kapatma_gunceller(self):
        o = self.ac(self.calisma())
        karar = [{"karar": "Fatura sayaç kaydından hesaplanır", "neden": GEREKCE, "anahtar": SOZCUK}]
        ilk = kapat(self.depo, o.kimlik, ANLATIM, "devam", kararlar=karar)
        son = kapat(self.depo, o.kimlik, ANLATIM + " İkinci aşama da bitti.", "yok, iş tamam", kararlar=karar)
        self.assertEqual(ilk["kayit"], son["kayit"])
        self.assertIn("İkinci aşama", self.dosya(son["kayit"]))
        with Indeks(self.depo) as ind:
            self.assertEqual((len(ind.hepsi("karar")), len(ind.hepsi("oturum"))), (1, 1))
        self.assertNotIn("devam", self.dosya("projeler/defter/DURUM.md"))

    def test_paralel_oturumlar_siradaki_isi_silmez(self):
        r = self.calisma()
        a, b = self.ac(r), self.ac(r)
        kapat(self.depo, a.kimlik, ANLATIM, "A işini sürdür")
        kapat(self.depo, b.kimlik, ANLATIM, "B işini sürdür")
        kapat(self.depo, a.kimlik, ANLATIM, "A işinin ikinci adımı")
        d = self.dosya("projeler/defter/DURUM.md")
        self.assertIn("B işini sürdür", d)
        self.assertIn("A işinin ikinci adımı", d)
        self.assertNotIn("A işini sürdür", d)

    def test_kisa_kayit_ve_bilinmeyen_oturum(self):
        o = self.ac(self.calisma())
        for girdi in ((o.kimlik, "bitti", "x"), (o.kimlik, ANLATIM, " "), ("abcdef123456", ANLATIM, "x"), ("../../x", ANLATIM, "x")):
            with self.assertRaises(OturumHatasi):
                kapat(self.depo, *girdi)

    def test_onceden_degismis_dosya_sayilmaz(self):
        r = self.calisma()
        (r / "eski.py").write_text("x")
        os.utime(r / "eski.py", (time.time() - 900,) * 2)
        o = self.ac(r)
        time.sleep(0.02)
        (r / "yeni.py").write_text("x")
        self.assertEqual(o.degisenler(), ["yeni.py"])

    def test_dokum_varsa_baska_oturumun_isi_karismaz(self):
        r = self.calisma()
        d = self.yer / "dokum.jsonl"
        o = self.ac(r, dokum=str(d))
        satir = lambda yol, an: json.dumps({"type": "assistant", "timestamp": an, "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": yol}}]}})  # noqa: E731
        an = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        d.write_text("\n".join([satir(f"{r}/benim.py", an), satir(f"{r}/once.py", "2020-01-01T00:00:00Z"), satir("/baska/yer.py", an), '{"file_path" bozuk']))
        (r / "baskasinin.py").write_text("x")
        self.assertEqual(o.degisenler(), ["benim.py"])

    def test_acilis_butcesi(self):
        for i in range(12):
            self.yaz(f"Karar {i}: " + "uzun başlık " * 10, proje="defter", anahtar=[f"k{i}", "ortak"])
        o = self.ac(self.calisma())
        kapat(self.depo, o.kimlik, ANLATIM * 20, "sıradaki " * 200, durum="durum " * 400, takilan="takılan " * 200)
        for sinir in (3000, 1500, 900):
            self.depo.ayar["butce"]["acilis"] = sinir
            p = acilis(self.depo, o)
            self.assertLessEqual(len(p), sinir)
            self.assertIn(o.kimlik, p.split("\n")[0])
            self.assertIn("`kapat`", p)


class Kancalar(Zemin):
    def setUp(self):
        super().setUp()
        self.r = self.calisma()
        self.g = {"session_id": "s1", "cwd": str(self.r)}

    def test_acilis_ve_sessiz_cekilme(self):
        self.assertIn("sinaps açılış paketi · oturum", self.eklenen("oturum-basi", **self.g))
        self.assertIsNone(self.kanca("mesaj", session_id="bilinmeyen", prompt="fatura sayaç kaydı"))
        from sinaps.kanca import calistir
        self.assertIsNone(calistir("oturum-basi", self.g, str(self.yer / "yok")))

    def test_ilgili_kayit_komsusuyla_bir_kez_gelir(self):
        a = self.yaz()
        b = self.yaz("Toplantılar salı günü yapılır", "Herkesin boş olduğu tek gün salı; cuma denenmişti olmadı.", ["takvim", "meeting"],
                     baglar=[{"kimlik": a["kimlik"], "tur": "dayanir", "neden": "fatura günü salıya denk geliyor"}])
        self.eklenen("oturum-basi", **self.g)
        m = self.eklenen("mesaj", **self.g, prompt="fatura sayaç kaydından mı hesaplanacaktı")
        self.assertIn(a["dosya"], m)
        self.assertIn("↳ dayanır (fatura günü", m)
        self.assertIn(b["kimlik"], m)
        self.assertEqual(self.eklenen("mesaj", **self.g, prompt="fatura sayaç kaydından mı hesaplanacaktı"), "")

    def test_alakasiz_ve_otomatik_iletide_susar(self):
        self.yaz()
        self.eklenen("oturum-basi", **self.g)
        for ileti in ("devam et", "yarın hava nasıl olacak acaba", "[SYSTEM NOTIFICATION] fatura sayaç kaydı", "fatura uzay gemisi motoru nasıl çalışır"):
            self.assertEqual(self.eklenen("mesaj", **self.g, prompt=ileti), "", ileti)

    def test_oturum_butcesi_dolunca_susar(self):
        self.yaz()
        self.eklenen("oturum-basi", **self.g)
        o = Oturum.istemciden(self.depo, "s1")
        o.veri["eklenenKarakter"] = self.depo.ayar["butce"]["oturum"] - 50
        o.sakla()
        self.assertEqual(self.eklenen("mesaj", **self.g, prompt="fatura sayaç kaydı"), "")

    def test_dur_bir_kez_hatirlatir(self):
        self.eklenen("oturum-basi", **self.g)
        self.assertIsNone(self.kanca("dur", **self.g))
        o = Oturum.istemciden(self.depo, "s1")
        o.veri.pop("gitBakis")
        o.sakla()
        time.sleep(0.02)
        for i in range(9):
            (self.r / f"d{i}.py").write_text("x")
        self.assertIsNone(self.kanca("dur", **self.g, stop_hook_active=True))
        self.assertEqual(self.kanca("dur", **self.g)["decision"], "block")
        self.assertIsNone(self.kanca("dur", **self.g))

    def test_kayitsiz_kapanan_oturum_taslak_birakir(self):
        self.eklenen("oturum-basi", **self.g)
        time.sleep(0.02)
        (self.r / "yarim.py").write_text("x")
        self.kanca("oturum-sonu", **self.g)
        p = self.eklenen("oturum-basi", session_id="s2", cwd=str(self.r))
        self.assertIn("kayıt yazılmadan kapandı", p)
        self.assertIn("yarim.py", p)

    def test_kaydi_olan_oturum_taslak_yazmaz(self):
        kimlik = self.eklenen("oturum-basi", **self.g).split("oturum ")[1].split()[0]
        time.sleep(0.02)
        (self.r / "sayac.py").write_text("x")
        kapat(self.depo, kimlik, ANLATIM, "devam")
        once = git(self.depo.kok, "rev-parse", "HEAD")
        self.kanca("oturum-sonu", **self.g)
        self.assertEqual(git(self.depo.kok, "rev-parse", "HEAD"), once)


class Sikisma(Zemin):
    def setUp(self):
        super().setUp()
        self.r = self.calisma()
        self.dokum = self.yer / "dokum.jsonl"
        self.g = {"session_id": "s1", "cwd": str(self.r), "transcript_path": str(self.dokum)}
        self.dokum.write_text("")
        self.kimlik = self.eklenen("oturum-basi", **self.g).split("oturum ")[1].split()[0]
        time.sleep(0.02)

    def konus(self, *iletiler, **ek):
        with open(self.dokum, "a") as d:
            for i in iletiler:
                d.write(json.dumps({"type": "user", "message": {"role": "user", "content": i}, **ek}) + "\n")

    def degistir(self, ad):
        with open(self.dokum, "a") as d:
            icerik = [{"type": "tool_use", "name": "Edit", "input": {"file_path": str(self.r / ad)}}]
            d.write(json.dumps({"type": "assistant", "timestamp": datetime.now(timezone.utc).isoformat(), "message": {"content": icerik}}) + "\n")

    def test_istekler_ve_dosyalar_ozetten_sonra_gelir(self):
        self.konus("en eski istek burada", "faturayı sayaçtan hesapla", "<sistem-notu>gizli araç metni</sistem-notu>", [{"type": "tool_result", "content": "çıktı"}])
        self.konus("özetin kendisi", isCompactSummary=True)
        self.konus([{"type": "text", "text": "şimdi raporu düzelt"}], "Tool loaded.", "son olarak testleri koş")
        self.degistir("ana.py")
        self.assertIsNone(self.kanca("sikisma", **self.g))
        p = self.eklenen("oturum-basi", **self.g, source="compact")
        self.assertIn(f"oturum {self.kimlik}", p)
        self.assertIn("- faturayı sayaçtan hesapla\n- şimdi raporu düzelt\n- son olarak testleri koş", p)
        self.assertIn("ana.py", p)
        self.assertIn("Bu oturumun kaydı yok", p)
        for yok in ("en eski", "gizli araç", "özetin kendisi", "Tool loaded"):
            self.assertNotIn(yok, p)

    def test_taslak_yazilir_istekler_kasaya_girmez(self):
        self.konus("bu cümle yalnız bu makinede kalır")
        self.degistir("ana.py")
        self.kanca("sikisma", **self.g)
        yol = Oturum.bul(self.depo, self.kimlik).kayit_yolu()
        self.assertIn("ana.py", self.dosya(yol))
        self.assertNotIn("bu cümle", git(self.depo.kok, "log", "-p"))
        kapat(self.depo, self.kimlik, ANLATIM, "devam")
        self.degistir("yeni.py")
        self.kanca("sikisma", **self.g)
        self.assertIn(ANLATIM, self.dosya(yol))  # asıl kaydın üstüne taslak yazılmaz
        self.assertNotIn("kaydı yok", self.eklenen("oturum-basi", **self.g, source="compact"))

    def test_baska_oturumun_dosyasi_yazilmaz(self):
        self.konus("yalnız soru sordum")
        (self.r / "baskasinin.py").write_text("x")
        self.kanca("sikisma", **self.g)
        self.assertEqual(Oturum.bul(self.depo, self.kimlik).veri["sikisma"]["degisen"], [])
        self.assertFalse(self.depo.var(Oturum.bul(self.depo, self.kimlik).kayit_yolu()))

    def test_gizli_veri_iceren_istek_tutulmaz(self):
        self.konus("anahtarım bu: sk-" + "aB3dE5fG7hJ9kL1m" * 3, "raporu düzelt")
        self.kanca("sikisma", **self.g)
        self.assertEqual(Oturum.bul(self.depo, self.kimlik).veri["sikisma"]["istekler"], ["raporu düzelt"])

    def test_dokum_okunamazsa_susar(self):
        self.dokum.write_bytes(b'{"type":"user", bozuk\n\xff\xfe"user"\n[1,"user"]\n')
        self.kanca("sikisma", **self.g)
        self.assertEqual(Oturum.bul(self.depo, self.kimlik).veri["sikisma"], {"istekler": [], "degisen": []})
        self.kanca("sikisma", session_id="s1", transcript_path=str(self.yer / "yok"))

    def test_ozetten_sonra_kayitlar_yeniden_gelebilir(self):
        self.yaz()
        soru = {**self.g, "prompt": "fatura sayaç kaydından mı hesaplanacaktı"}
        self.assertTrue(self.eklenen("mesaj", **soru))
        self.eklenen("oturum-basi", **self.g, source="resume")
        self.assertFalse(self.eklenen("mesaj", **soru))
        self.eklenen("oturum-basi", **self.g, source="compact")
        self.assertTrue(self.eklenen("mesaj", **soru))

    def test_butce_ve_baska_klasor(self):
        self.konus(*("çok uzun istek " * 60 + str(i) for i in range(3)))
        self.kanca("sikisma", **self.g)
        self.assertLessEqual(len(self.eklenen("oturum-basi", **self.g, source="compact")), self.depo.ayar["butce"]["acilis"])
        baska = self.eklenen("oturum-basi", session_id="s1", cwd=str(self.calisma("baska")), source="resume")
        self.assertNotIn(self.kimlik, baska)
