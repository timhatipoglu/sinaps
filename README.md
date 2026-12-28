# Sinaps

Yapay zekâ asistanları için ortak, yerel hafıza. Kullandığın bütün asistanlar aynı kasayı okur ve yazar; biri kaldığı yeri bırakır, öteki oradan devam eder.

Kasa düz Markdown dosyalarından oluşan bir git deposudur. Obsidian ile açılır, elle düzenlenir, başka bir araca gerek duymadan okunur.

## Ne yapar

- **Neden'i saklar.** Her karar ve ders gerekçesiyle yazılır; gerekçesiz kayıt kabul edilmez.
- **Kayıtları bağlar.** `dayanır`, `geliştirir`, `çelişir`, `ilgili`: her bağın bir türü ve bir cümlelik nedeni vardır. Bir kayıt bulunduğunda bağlı oldukları da gelir.
- **Haritayı gösterir.** `harita` komutu bütün kayıtları ve bağları gezilebilir tek bir HTML sayfasına çizer. Yazılmış bağlar ile sözcük benzerliğinden gelen öneriler ayrı görünür.
- **Bağlamı şişirmez.** Eski kayıt silinmez ama asistana da yığılmaz: açılış paketi en çok 3.000, tek ileti en çok 1.300, bütün oturum en çok 12.000 karakter ekler. İletiyle ilgili kayıt yoksa susar. Geçersiz kılınan kayıt kasada kalır, asistana yenisi gider.
- **Uzun sohbette kopmaz.** Asistan sohbeti özetlemeden hemen önce son isteklerin ve değişen dosyalar kaydedilir, özetten sonra oturumun kendi kaldığı yerle birlikte geri verilir. İsteklerin metni yalnız o bilgisayarda kalır.
- **Kendini sorgulatır.** `denetle` çelişen, tekrarlanan, dayanağı ya da dosyası kalmamış ve uzun süredir doğrulanmamış kayıtları, bir de hiç bağı olmayan kayıtların en yakınını listeler. Hiçbirini kendiliğinden değiştirmez.
- **Haftayı toparlar.** `gozden-gecir` son yedi günde ne yapıldığını, hangi işlerin yarım kaldığını ve hangi kayıtların düzeltilmesi gerektiğini tek listede verir. Bir hafta geçince asistan bunu kendisi önerir; hiçbir kaydı sormadan değiştirmez. Başka bir oturumdan kalan iş bittiyse söylemen yeter; asistan onu `kapat` ile listeden düşürür.
- **Yanlışı geri alır.** `geri-al` bir yazmayı eski hâline döndürür. Belge sonradan değişmişse dokunmaz ve nedenini söyler.
- **Sessizce bozulmaz.** Asistan bağlantısı koparsa, arka planda hata olursa ya da kasanın yedeği eskirse `saglik` söyler.

## Gerekenler

Python 3.11+ ve git. Başka paket yoktur.

## Kurulum

```bash
git clone https://github.com/timhatipoglu/sinaps.git
cd sinaps
python3 sinaps.py kur --kasa ~/beyin --dene
```

`--dene` hiçbir şey yazmadan yapılacakları listeler. Listeyi uygun bulursan aynı komutu `--dene` olmadan çalıştır. Değiştirilen her ayar dosyasının yedeği yanına alınır; `python3 sinaps.py kaldir` ayarları temizler, kasaya dokunmaz.

| Asistan | Bağlantı |
|---|---|
| Claude Code, Codex | Kurulum bağlar. Oturum başı, ileti ve oturum sonu kendiliğinden işlenir. |
| Cursor, Antigravity | Kurulum bağlar. Kanca yoktur; asistan hafıza araçlarını kendi çağırır. |
| MCP destekleyen başka araçlar, yerel model uygulamaları | Kurulumun sonunda yazılan sunucu komutunu aracın MCP ayarına ekle. |

Program klasörünü sonradan taşırsan `kur` komutunu yeniden çalıştır; asistanlar programı bulunduğu yerden açar.

## Güncelleme

1. Açık asistanlarını kapat. Açık kalan asistan eski sürümle yazmayı sürdürür ve sıradaki işler listesini kısaltabilir.
2. Tek bir asistana "Sinaps'ı güncelle" yaz ya da program klasöründe şunu çalıştır:

```bash
git pull
```

3. O asistanı da kapatıp yeniden aç; yeni araçlar ancak o zaman görünür.

Aynı kasayı birkaç bilgisayarda kullanıyorsan hepsini güncelle. Program ile kasa ayrı depolar olduğu için kayıtlarına dokunulmaz. Yeni sürüm yeni bir asistan desteği getirdiyse `kur` komutunu aynı kasayla yeniden çalıştır; var olan ayarların ve kayıtların korunur.

Güncelleme alabilmek için programı kendi hesabına kopyalama (fork), doğrudan bu depodan indir. Özel olması gereken program değil, kasandır.

## Birden çok bilgisayar

Program ile hafıza ayrı yerlerde durur. Bu depo yalnız programdır; kayıtların kasada, kendi **özel** git deponda yaşar. Kasanı herkese açık bir depoya koyma.

GitHub'da kendi hesabında boş ve **private** bir depo aç (README ekleme). İlk bilgisayarda kasayı ona bağla:

```bash
python3 sinaps.py kur --kasa ~/beyin --uzak <özel-depo-adresi>
python3 sinaps.py esitle --kasa ~/beyin
```

Öteki bilgisayarda programı yine bu depodan indir ve aynı kurulum komutunu çalıştır. Kasa klasörü yoksa bütün kayıtlar uzak depodan indirilir, hafıza sıfırdan başlamaz. Windows'ta `python3` yerine `py` yazılır.

Sonrası kendiliğinden yürür: oturum açılırken öteki bilgisayarda yazılanlar alınır, oturum kapanırken bu bilgisayarda yazılanlar gönderilir. İki bilgisayar aynı anda yazabilir; aynı satır iki yerde değişmişse Sinaps birleştirmeyi geri alır ve sana söyler.

`kisisel/` klasörü ve arama indeksi gönderilmez. İndeks her bilgisayarda yeniden kurulur.

## Yedek

Uzak depo kullanmıyorsan kasayı dış diske yedekle:

```bash
python3 sinaps.py yedekle --kasa ~/beyin --yer <dış-disk-klasörü>
```

Bütün geçmiş tek dosyaya yazılır ve doğrulanır; klasörde kasanın en yeni beş yedeği tutulur. Geri yüklemek için Sinaps gerekmez, `git clone <yedek-dosyası> beyin` yeter. Elle yazıp henüz kaydetmediğin notları da katmak için `--hepsi` ekle. `kisisel/` klasörü yedeğe girmez, onu ayrıca kopyala.

## Komutlar

| Komut | İş |
|---|---|
| `ara "sorgu"` | Kayıtlarda arar |
| `oku` | Bir kaydı tamamıyla ve bağlarıyla gösterir |
| `karar`, `ders` | Gerekçeli kayıt yazar |
| `bagla` | İki kaydı türü ve nedeniyle bağlar |
| `gecersiz` | Eskiyen kaydı işaretler |
| `zaman --gun 3` | Son günlerde ne yapıldığını gösterir; `--kimlik` ile bir kaydın öncesini ve sonrasını |
| `gozden-gecir` | Haftalık gözden geçirme: ne oldu, ne yarım kaldı, ne düzeltilmeli |
| `denetle` | Şüpheli kayıtları listeler; `--dogrulanan` hâlâ doğru olanı işaretler |
| `geri-al` | Son yazmaları listeler, commit verilirse onu geri alır |
| `harita --ac` | Zihin haritasını çizer ve açar |
| `saglik` | Kasanın, bağlantıların ve yedeğin durumunu ölçer |
| `yedekle --yer` | Kasayı tek dosya olarak yedekler |
| `esitle` | Kasayı git uzak deposuyla eşitler |

Seçenekler için `python3 sinaps.py <komut> --help`.

## Güvenlik ve gizlilik

- Sinaps'ın kendisi hiçbir sunucuya bağlanmaz, model çağırmaz, ölçüm göndermez. Tek ağ işlemi, sen bir uzak depo tanımlarsan çalışan `git` eşitlemesidir.
- Asistana verilen kayıtlar asistanın kendi bağlamına girer. Asistanın bulutta çalışıyorsa bu metin o sağlayıcıya gider. Kurum içi veride kurum içi model kullan.
- API anahtarı, parola ve özel anahtar içeren kayıt reddedilir. T.C. kimlik no, IBAN ve kart numarası sağlama hesabıyla tanınır ve reddedilir; telefon ve e-posta uyarı verir. Aynı denetim eşitlemeden önce yeniden yapılır. Denetim kalıplara dayanır, her sızıntıyı yakalayacağı garanti edilmez.
- `kisisel/` klasörü aranmaz, asistana verilmez, git'e girmez.
- Kasa dışına yazılamaz; kasa içindeki kısayollar (sembolik bağ) izlenmez.
- Geri alınan ya da geçersiz sayılan kayıt git geçmişinde kalır. Kasaya yanlışlıkla gizli bilgi girdiyse o bilgiyi değiştir, geri almak yetmez.
- Kasa şifrelenmez. Disk şifrelemesi ve dosya izinleri işletim sisteminin işidir.

## Sınırlar

Arama sözcük temellidir: ekleri ve küçük yazım hatalarını yakalar, hiç ortak sözcüğü olmayan eş anlamlıyı yakalamaz. Bu yüzden her kayda farklı söyleyişlerden anahtar sözcükler yazılır.

## Geliştirme

```bash
python3 -m unittest discover -s tests -t .
```

## Lisans

Apache-2.0. Ayrıntı: [LICENSE](LICENSE).
