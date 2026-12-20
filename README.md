# pusulam-veri

Pusulam uygulaması için **güncel enflasyon ve faiz verilerini** her gün otomatik hazırlayan küçük proje.

GitHub her sabah TCMB'nin ücretsiz veri servisinden (EVDS) son rakamları alır, hesaplar ve
`data/guncel.json` dosyasına yazar. Uygulama bu dosyayı okuyarak **Kokpit › Güncel veriler**
bölümünü kendiliğinden günceller. Sizin her ay elle rakam girmeniz gerekmez.

Bu depoda **kişisel veriniz yoktur**. Yalnızca herkese açık makro veriler (TÜFE, mevduat faizi,
TCMB fonlama faizi) bulunur. Bu yüzden depo "Public" (herkese açık) olabilir.

---

## Kurulum (bir kez, yaklaşık 15 dakika)

### 1) GitHub hesabı açın (hesabınız varsa geçin)

1. https://github.com/signup adresine gidin.
2. E-posta, şifre ve kullanıcı adı girin. **Kullanıcı adınızı not edin**, 7. adımda lazım olacak.
3. E-postanıza gelen kodla hesabı doğrulayın.

### 2) Yeni bir depo (repository) oluşturun

1. GitHub'a giriş yapın, sağ üstteki **+** işaretine, sonra **New repository**'ye tıklayın.
2. **Repository name** kutusuna `pusulam-veri` yazın.
3. **Public** seçili olsun. (Uygulama dosyayı şifresiz okuyabilsin diye. İçinde kişisel veri yok.)
4. "Add a README file" ve diğer kutuları **işaretlemeyin**.
5. **Create repository** düğmesine tıklayın.

### 3) Bu klasördeki dosyaları yükleyin

Bilgisayarınızdaki `pusulam-veri` klasöründe şunlar var:

```
.github/workflows/guncel-veri.yml   ← otomatik çalışma ayarı
scripts/guncel_veri.py              ← veriyi çeken program
data/guncel.json                    ← verilerin yazıldığı dosya (şimdilik elle girdiğiniz değerler)
README.md                           ← bu dosya
```

1. Yeni deponuzun sayfasında **uploading an existing file** bağlantısına tıklayın
   (göremiyorsanız: **Add file › Upload files**).
2. Windows Gezgini'nde `pusulam-veri` klasörünü açın. İçindeki **`.github`, `scripts`, `data`
   klasörlerini ve `README.md` dosyasını** birlikte seçip tarayıcıdaki yükleme alanına sürükleyin.
   (Klasörün kendisini değil, **içindekileri** sürükleyin.)
3. Aşağıdaki **Commit changes** düğmesine tıklayın.
4. Depo sayfasında `.github` klasörünü görüyorsanız bu adım tamam.

**`.github` klasörü yüklenmediyse** (bazı tarayıcılar noktayla başlayan klasörleri atlar):

1. Depo sayfasında **Add file › Create new file**'a tıklayın.
2. Dosya adı kutusuna tam olarak şunu yazın: `.github/workflows/guncel-veri.yml`
   (Her `/` yazdığınızda GitHub bunu klasöre çevirir, bu normal.)
3. Bilgisayarınızda `.github\workflows\guncel-veri.yml` dosyasını Not Defteri ile açın,
   tamamını kopyalayıp (Ctrl+A, Ctrl+C) GitHub'daki büyük metin alanına yapıştırın.
4. **Commit changes...** › **Commit changes** düğmelerine tıklayın.

### 4) Ücretsiz EVDS API anahtarı alın

1. https://evds3.tcmb.gov.tr adresine gidin.
2. Sağ üstten **Giriş Yap** › **Üye Ol** ile ücretsiz üye olun ve e-postanızı doğrulayın.
3. Giriş yaptıktan sonra **Benim Sayfam › Profilim** sayfasını açın.
4. **API Key Kopyala** düğmesine tıklayın. Anahtar panoya kopyalanır.
   Bu anahtar size özeldir. Başka bir yere yapıştırmayın veya kimseyle paylaşmayın.

### 5) Anahtarı GitHub'a gizli olarak kaydedin

1. GitHub'da depo sayfanızda üstteki **Settings** sekmesine tıklayın.
2. Soldaki menüde **Secrets and variables › Actions**'a tıklayın.
3. Yeşil **New repository secret** düğmesine tıklayın.
4. **Name**: `EVDS_KEY` (büyük harflerle, tam olarak böyle)
5. **Secret**: 4. adımda kopyaladığınız anahtarı yapıştırın (Ctrl+V). Başında ve sonunda boşluk olmasın.
6. **Add secret** düğmesine tıklayın.

Anahtar şifreli olarak saklanır. Kayıtlarda (loglarda) görünmez ve depoda yer almaz.

### 6) İlk çalıştırmayı elle başlatın

1. Depo sayfasında üstteki **Actions** sekmesine tıklayın.
   GitHub "Workflows aren't being run on this repository" gibi bir uyarı gösterirse
   **I understand my workflows, go ahead and enable them** düğmesine tıklayın.
2. Soldaki listede **Güncel veri**'ye tıklayın.
3. Sağdaki **Run workflow** › yeşil **Run workflow** düğmesine tıklayın.
   ("Yalnızca seri kodlarını kontrol et" kutusunu boş bırakın.)
4. Birkaç saniye sonra listede yeni bir satır belirir. Satıra tıklayın, sonra **guncelle**'ye tıklayın.
   - Yeşil tik ✅ çıktıysa çalıştırma başarılı demektir. **Verileri çek ve hesapla** adımını açarsanız
     her veri için `✓` (geldi) ya da `!` (gelmedi, eski değer korundu) satırlarını görürsünüz.
   - Kırmızı çarpı ❌ çıktıysa aşağıdaki **Sorun giderme** bölümüne bakın.
5. Bundan sonrası otomatik: Program **her sabah 07:15'te** çalışır, ayın 3-5'inde ise
   TÜİK enflasyonu açıklandıktan sonra **11:45'te bir kez daha** çalışır. Veri değiştiyse
   `data/guncel.json` güncellenir. Değişmediyse hiçbir şey yapılmaz.

### 7) Veri adresini uygulamaya yapıştırın

Uygulamanın okuyacağı adres şudur (`KULLANICI` yerine kendi GitHub kullanıcı adınızı yazın):

```
https://raw.githubusercontent.com/KULLANICI/pusulam-veri/main/data/guncel.json
```

Örnek: kullanıcı adınız `ayse123` ise adres
`https://raw.githubusercontent.com/ayse123/pusulam-veri/main/data/guncel.json` olur.

Adresi tarayıcıda açıp rakamları görebildiğinizi kontrol edin. Sonra Pusulam'da
**Kokpit › Güncel veriler › Otomatik veri adresi** alanına yapıştırın.

> Not: GitHub bu dosyayı birkaç dakika önbellekte tutar. Yeni bir güncellemeden sonra uygulamada
> görünmesi 5 dakikayı bulabilir.

---

## Sorun giderme

**Actions'ta kırmızı çarpı ❌ var**
Çalıştırmaya tıklayın, kırmızı adımı açın ve son satırlara bakın:

| Kayıtta gördüğünüz | Anlamı ve çözümü |
|---|---|
| `EVDS_KEY tanımlı değil` | 5. adım yapılmamış ya da ad farklı yazılmış. Ad tam olarak `EVDS_KEY` olmalı. |
| `hiçbir seri çekilemedi` ve `HTTP 401` / `HTTP 403` | Anahtar yanlış ya da eksik kopyalanmış. EVDS'de **Profilim › API Key Kopyala** ile yeniden kopyalayın. GitHub'da **Settings › Secrets and variables › Actions** sayfasında `EVDS_KEY`'in yanındaki kalem simgesine tıklayın ve yeni anahtarı yapıştırın. |
| `hiçbir seri çekilemedi` ve `bağlantı hatası` / `HTTP 5xx` | EVDS geçici olarak kapalı. Bir sonraki gün kendiliğinden yeniden dener. Beklemek istemezseniz birkaç saat sonra **Run workflow** ile elle çalıştırın. |
| `Değiştiyse kaydet` adımında `permission denied` / `403` | **Settings › Actions › General › Workflow permissions** bölümünde **Read and write permissions**'ı seçip **Save**'e tıklayın. |

**Bazı satırlarda `!` var ama sonuç yeşil**
Bu bir hata değildir. O veri bu sefer gelmemiş, dosyada **eski değeri korunmuştur**. Uygulama çalışmaya devam eder.
Sürekli aynı satır `!` gösteriyorsa, büyük olasılıkla seri kodu doğrulanmamış (TODO) olanlardan biridir. Aşağıdaki maddeye bakın.

**Seri kodlarını kontrol etmek (TODO olanlar)**
`scripts/guncel_veri.py` dosyasının başındaki **AYAR BLOĞU**'nda bazı kodlar `TODO` diye işaretli.
Bunlar resmi numaralandırmadan çıkarıldı ama EVDS'de canlı olarak denenemedi.

1. **Actions › Güncel veri › Run workflow** düğmesine tıklayın.
2. **"Yalnızca seri kodlarını kontrol et"** kutusunu işaretleyin ve çalıştırın. Bu çalıştırma dosyaya bir şey yazmaz.
3. **Seri kodlarını kontrol et** adımında TÜFE veri grubundaki **tüm serilerin kodu ve adı** listelenir.
   Altında da ayar bloğundaki her kodun sonucu (`✓` ya da `!`) görünür.
4. `!` alan bir kalemin doğru kodunu listeden bulun. Depoda `scripts/guncel_veri.py` dosyasını açın,
   kalem simgesine (Edit) tıklayın, kodu değiştirin ve **Commit changes**'a tıklayın.

Program kod yanlışsa seri adına göre **kendiliğinden de arar**. Bulursa kayıtta
`→ ... seri listesinde bulundu: TP.... Ayar bloğunu bu kodla güncelleyin.` satırı çıkar.

**Otomatik çalışma durdu**
GitHub, herkese açık depolarda **60 gün boyunca hiç değişiklik olmazsa** zamanlanmış çalışmaları durdurur.
Normalde faizler her hafta değiştiği için bu olmaz. Olursa **Actions** sekmesinde çıkan
**Enable workflow** düğmesine tıklamanız yeterlidir.

---

## Teknik bölüm

### Dosya biçimi (`data/guncel.json`)

```jsonc
{
 "v": 1,
 "updated": "2026-12-17T04:16:02Z",   // son veri değişikliği (UTC)
 "upd": "2026-12-17",                 // aynı, Türkiye tarihi (uygulamadaki cfg.gv.upd)
 "source": "TCMB EVDS",
 "enf": {"ay": "2026-11", "aylik": 1.11, "onceki": 2.58, "yillik": 30.08, "ytd": 28.94,
         "ort12": 31.13, "cekirdek": 27.92, "seri": [12 aylık % değişim, eskiden yeniye]},
 "kalem": [{"k": "market", "n": "Market", "s": "Gıda ve alkolsüz içecekler", "y": 31.5, "a": 2.24}, ...],
 "faiz": {"m3": 43.78, "y1": 33.26, "tcmb": 39.0, "tcmbD": 3.0, "tarih": "2026-12-04"},
 "seriler": {...}                     // hangi EVDS serisinin kullanıldığı (bilgi amaçlı)
}
```

`enf`, `kalem` ve `faiz` alanları uygulamadaki `state.cfg.gv` ile birebir aynıdır. `kalem` anahtarları
(`market`, `kira`, `fatura`, `ulasim`, `yakit`, `egitim`, `saglik`, `abonelik`, ve varsa `lokanta`, `giyim`)
uygulamanın kullandığı anahtarlardır. Liste yıllık artışa göre büyükten küçüğe sıralanır, en çok 16 kalem içerir.

### Hesaplar

TÜFE endeksinden (2025=100) hesaplanır:

- `aylik` = bu ay / geçen ay − 1
- `onceki` = geçen ayın aylık değişimi
- `yillik` = bu ay / geçen yılın aynı ayı − 1
- `ytd` = bu ay / geçen yılın Aralık ayı − 1
- `ort12` = **TÜİK'in "12 aylık ortalamalara göre değişim"** tanımı: son 12 ayın endeks ortalaması /
  önceki 12 ayın endeks ortalaması − 1. Konut kirası artış üst sınırı (TBK md. 344) bu orandır.
  "Son 12 yıllık oranın ortalaması" **değildir**. İkisi farklı sonuç verir, resmi olan ortalamaların oranıdır.
- `cekirdek` = C endeksinin yıllık değişimi
- `kalem[].y / .a` = ilgili alt endeksin yıllık / aylık değişimi
- `faiz.m3`, `faiz.y1` = haftalık akım TL mevduat ağırlıklı ortalama faizinin son değeri.
  `faiz.tarih` = bu haftanın tarihi.
- `faiz.tcmb` = TCMB ağırlıklı ortalama fonlama maliyeti (son gün).
  `faiz.tcmbD` = 28 gün önceki değere göre fark (puan).

Doğrulama: yüzdeler −50…300 aralığında olmalı. Endekste bir ayda %50'den büyük sıçrama varsa seri reddedilir
(farklı temel yıllar karışmasın diye). Aralık dışı ya da gelmeyen her parça için **önceki JSON'daki değer korunur**.
Program yalnızca hiçbir seri çekilemezse hata koduyla biter. Veri değişmediyse dosya yazılmaz, bu yüzden boş commit oluşmaz.

### EVDS API (2026 itibarıyla)

- Adres: `https://evds3.tcmb.gov.tr/igmevdsms-dis/` (eski `evds2.tcmb.gov.tr/service/evds/` artık çalışmıyor.
  Oraya gelen istek evds3 ana sayfasına yönlendiriliyor.) Gerekirse `EVDS_BASE` ortam değişkeniyle değiştirilebilir.
- Seri isteği: `…/igmevdsms-dis/series=KOD1-KOD2&startDate=GG-AA-YYYY&endDate=GG-AA-YYYY&type=json`
  (isteğe bağlı: `&frequency=1…8` [5 = aylık], `&aggregationTypes=avg|min|max|first|last|sum`,
  `&formulas=1…8`). Parametreler `?` olmadan doğrudan yola eklenir.
- **API anahtarı HTTP başlığında `key` adıyla gönderilir**. Anahtarı adrese eklemek 2024'ten beri kabul edilmiyor.
- Yanıt: `{"items": [{"Tarih": "2026-11", "TP_TUKFIY2025_GENEL": "…", "UNIXTIME": …}, …]}`.
  Kolon adı, seri kodundaki noktaların `_` olmuş hâlidir.
- Seri listesi: `…/igmevdsms-dis/serieList/type=json&code=VERI_GRUBU` (`SERIE_CODE`, `SERIE_NAME`).
- TÜİK, Ocak 2026 verisiyle TÜFE'yi **2025=100** temel yılına taşıdı. Eski `TP.FG.J0` (2003=100) serisi EVDS'de arşivlendi
  ve yeni ay vermiyor. Yeni seri `TP.TUKFIY2025.GENEL`, 2005'e kadar zincirlenmiş olarak geriye gidiyor.

### Kullanılan seri kodları

| Alan | Kod | Durum |
|---|---|---|
| TÜFE genel | `TP.TUKFIY2025.GENEL` (grup `bie_tukfiy2025`) | doğrulandı (birden çok kaynak) |
| Çekirdek C | `TP.FE25.OKTG04` | doğrulandı (iki kaynak) |
| Market · Gıda ve alkolsüz içecekler | `TP.TUKFIY2025.01` | doğrulandı (tek kaynak) |
| Kira · Gerçek kira | `TP.FE25.OKTG24` | doğrulandı (tek kaynak) |
| Fatura · Elektrik, gaz ve diğer yakıtlar | `TP.TUKFIY2025.045` | **TODO** (COICOP 04.5'ten çıkarım) |
| Ulaşım · Ulaştırma | `TP.TUKFIY2025.07` | **TODO** (COICOP 07) |
| Yakıt · Kişisel ulaşım araçları için yakıt | `TP.TUKFIY2025.0722` | **TODO** (COICOP 07.2.2) |
| Eğitim | `TP.TUKFIY2025.10` | **TODO** (COICOP 10) |
| Sağlık | `TP.TUKFIY2025.06` | **TODO** (COICOP 06) |
| Abonelikler · Bilgi ve iletişim | `TP.TUKFIY2025.08` | **TODO** (COICOP 08) |
| Lokanta · Lokanta ve konaklama | `TP.TUKFIY2025.11` | **TODO** (COICOP 11) |
| Giyim · Giyim ve ayakkabı | `TP.TUKFIY2025.03` | **TODO** (COICOP 03) |
| Mevduat 3 aya kadar (TL, haftalık akım) | `TP.TRY.MT02` | doğrulandı (tek kaynak, `MT01` = 1 aya kadar) |
| Mevduat 1 yıl ve daha uzun | `TP.TRY.MT05` | **TODO** (MT01…MT06 sırasından çıkarım) |
| TCMB ağırlıklı ortalama fonlama maliyeti | `TP.APIFON4` | doğrulandı (birden çok kaynak) |

TODO kodlar yanlışsa program ilgili kalemi seri adına göre `bie_tukfiy2025` grubunda arar
(`desen` alanı). Bulamazsa eski değeri korur. Kesin doğrulama için **"Yalnızca seri kodlarını kontrol et"**
seçeneğiyle bir kez çalıştırın.

### Yerelde deneme

```
python scripts/guncel_veri.py --dry-run     # anahtarsız, gömülü örnek veriyle; öz sınamalar + çıktı, dosyaya yazmaz
EVDS_KEY=... python scripts/guncel_veri.py --kontrol
EVDS_KEY=... python scripts/guncel_veri.py
```

Örnek veri, 2024-2025 TÜİK aylık değişimleri ile Ara 2025-Kas 2026 serisinden üretilen bir endekstir.
Bu veriyle hesaplanan sonuç `yillik` 29,99, `ytd` 28,83, `ort12` 31,10 olur. Elle girilen değerler 30,08 / 28,94 / 31,13'tür.
Aradaki küçük fark, aylık oranların tek haneye yuvarlanmış olmasından kaynaklanır.

### Kaynaklar

- `evds` Python paketi (EVDS3 uyumlu sürüm 0.4): adres `https://evds3.tcmb.gov.tr/igmevdsms-dis/`, `key` başlığı,
  parametre adları, frekans/formül kodları, `serieList` uç noktası.
  https://github.com/fatihmete/evds · https://raw.githubusercontent.com/fatihmete/evds/master/evds/__init__.py
- `evdspy` (EVDS3, anahtarın HTTP başlığına taşınması, `TP.TUKFIY2025.GENEL`): https://github.com/SermetPekin/evdspy-repo
- TÜFE 2025=100 geçişi, `TP.FG.J0` arşivi, istek biçimi (`frequency=5`, `GG-AA-YYYY`, `key` başlığı):
  https://github.com/atkaksoy501/taksitci-site/pull/2 · https://github.com/0bera1/Kira-Cetveli ·
  https://github.com/slymnavci/valentra/pull/25
- `TP.FE25.OKTG04` (C), `TP.APIFON4` (AOFM): https://github.com/denizcakiroglu322/evds-mcp-server (src/series.ts)
- `TP.TUKFIY2025.01`, `TP.FE25.OKTG03/04/23/24`, `TP.TRY.MT02`: https://github.com/namikakmandev/namikakmandev.github.io/pull/114
- `TP.TRY.MT01` (1 aya kadar, haftalık, akım), parametrelerin `?` olmadan eklenmesi: https://github.com/helheimragnarok/try-tracker
- `TP.APIFON4`, `TP.BISPOLFAIZ.TUR`: https://github.com/softdevcan/RL-Trading-Project/pull/5
- 12 aylık ortalamalara göre değişim tanımı (ortalamaların oranı): https://github.com/0bera1/Kira-Cetveli ·
  https://github.com/necatia25/TUFE_Rates
- Mevduat faizi vade dilimleri (1 ay, 3 ay, 6 ay, 1 yıl, 1 yıl ve üzeri; haftalık akım, bileşik):
  TCMB metaveri belgesi "Mevduat Faiz Oranları (Haftalık Akım, Ağırlıklı Ortalama)", tcmb.gov.tr
- EVDS üyelik ve "Profilim › API Key Kopyala": https://evds3.tcmb.gov.tr (evds paketi README'si)

Veriler TCMB EVDS'den alınır (kaynak: TCMB). TCMB yalnızca veri sağlayıcıdır.
