#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pusulam · kart ve banka kampanyaları toplayıcısı (yalnızca standart kütüphane)

Bankaların herkese açık kampanya sayfalarını okur, data/kampanya.json dosyasına yazar.

  python scripts/kampanya.py            # tara ve yaz
  python scripts/kampanya.py --dry-run  # tara, özet yazdır, dosyaya yazma

Kurallar
  * Bir kaynak okunamazsa o kaynağın süresi dolmamış eski kayıtları korunur, "ok": false yazılır.
  * Ayrıntı sayfası yalnızca yeni kampanyada ya da 7 günde bir yeniden okunur (siteleri yormamak için).
  * Metinde bulunmayan bilgi tahmin edilmez; alan boş bırakılır.
  * Hiçbir kaynak okunamazsa dosyaya dokunulmaz ve program 1 ile biter.
"""
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DOSYA = Path(__file__).resolve().parent.parent / "data" / "kampanya.json"
UA = "Mozilla/5.0 (compatible; PusulamKampanya/1.0; +https://github.com/sunaoglu/pusulam-veri)"
TR = dt.timezone(dt.timedelta(hours=3))
YENILE_GUN = 7
AYLAR = ["ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik"]

# Sıra önemli değil; bir kampanya birden fazla sektöre girebilir. Desenler sade() metninde aranır.
SEKTOR = [
    ("sarj", r"elektrikli (arac )?sarj|sarj istasyon|\btrugo\b|\bzes\b|\besarj\b|voltrun|\bovolt|shell recharge|solarsarj"),
    ("dijital", r"dijital (platform|uyelik|abonelik|yayin)|netflix|prime video|amazon prime|disney ?(\+|plus)|spotify|youtube|deezer|apple (music|tv|one)\b|icloud|"
                r"google (play|one)\b|hbo ?max|\bblutv|\bexxen|\bgain\b|\btod\b|digiturk|\bbein\b|s ?sport ?(plus|\+)|tivibu|\bmubi\b|theatre clix|storytel|chatgpt|yapay zeka|playstation plus|game pass"),
    ("akaryakit", r"akaryakit|otogaz|\bshell\b|\bopet\b|petrol ofisi|\bbp\b|aytemiz|total ?energies|lukoil|\benyakit\b"),
    ("market", r"market|bizimtoptan|\bgida\b|migros|carrefour|\bgetir|macrocenter|kasap"),
    ("restoran", r"restoran|yeme icme|\bcoffy|domino|\bkafe|\bcafe|kahve|yemeksepeti|fast ?food|pastane|starbucks|pluxee|ev yemek|\byemek\b"),
    ("giyim", r"giyim|ayakkabi|\bmoda\b|tekstil|kozmetik|aksesuar|\bcanta|kuyum|optik|\bsaat\b|mucevher|waikiki|koton|beymen|altinyildiz|divarese|vakko|\bnetwork\b|w ?collection|farfetch|adidas|\bnike\b|fenerium|gulsha|atelier rebul|\bspor(da|cu)?\b(?! kulub| saray| salon| okul)"),
    ("eticaret", r"e[- ]?ticaret|hipicon|avansas|chippin|sosyopix|\bcicek|trendyol|pazarama|hepsiburada|amazon|pttavm|\bn11\b|online alisveris"),
    ("elektronik", r"elektronik|telekom|iletisim(?! (merkez|bilgi|numara))|teknoloji|\byepy|bilgisayar|notebook|telefon|monster|mediamarkt|\bvatan\b|\bvatan\'|turkcell pasaj|incehesap"),
    ("ev", r"mobilya|zara home|dekorasyon|beyaz esya|ev alet|yapi (market|sektor)|nalbur|iklimlendirme|klima|vaillant|baymak|daikin|demirdokum|alarko|mitsubishi electric|\bmiele|karaca\b|korkmaz|pasabahce|yatsan|\byatak\b|dayanikli tuketim|zuccaciye|ev tekstil|\btefal|\byatas|lazzoni|\bdyson|karcher|\bking\.com|\bmr usta"),
    ("seyahat", r"turizm|seyahat|havayol|hava yol|ucak|\botel|tatil|\btur\b|holiday|travel|duty free|arac kirala|rent a car|windy car|havalimani|lounge|\besim|yurt ?disi|obilet|otobus bilet|enuygun|buggy|viravira|resort"),
    ("saglik", r"saglik|hastane|eczane|\bdis\b(?! hat)|medikal"),
    ("egitim", r"egitim|\bokul|kirtasiye|\bkitap|idefix|\bd&r\b|kurs\b|universite"),
    ("sigorta", r"sigorta|emeklilik|kasko|\bdask\b"),
    ("fatura", r"fatura|otomatik odeme|odeme talimat|\bvergi|\bmtv\b|kamu odeme|\bsgk\b|\baidat"),
    ("eglence", r"sinema|bubilet|biletinial|\bpasso\b|biletix|istanbul modern|\bkonser|tiyatro|eglence|\boyun|hobi|muze|kultur|oyuncak|\blego\b|toyzz|cinemapink|bkm etkinlik|hediye bilet|\bmac(lari|i)? ?bilet|futbol|spor salonu|macfit|mac/one|sports area|nuspa"),
    ("ulasim", r"\blastik|otomotiv|renault|arac servis|goodyear|michelin|pirelli|petlas|continental|yedek parca|arac bakim|toplu tasima|ulasim kart|oto yikama|e-vinyet|otoyol|ekspertiz|otopark|\bvale\b|istanbul ?kart|otobus(?! bilet)|lastik oteli|\byoyo\b|\bmarti\b"),
    ("nakit", r"nakit avans|taksitli avans|ihtiyac kredi|avans hesap|esnek hesap|faizsiz kredi|alisveris kredi|ek hesap|mini kredi"),
    ("birikim", r"mevduat|vadeli hesap|vadeli tl|(hos ?geldin|tanisma|kacmaz|ek|gunluk) faiz|faizle kazan|birikim hesab|gunluk hesap|(altin|gumus) hesab|hisse senedi|\bviop\b|yatirim fon|eurobond"),
]
# Başlığa bakınca tek yere ait olduğu belli olanlar: ilk uyan geçerli, başka sektör eklenmez.
TEK = [(k, re.compile(d)) for k, d in (
    ("dijital", dict(SEKTOR)["dijital"]), ("sarj", dict(SEKTOR)["sarj"]),
    ("fatura", r"otomatik fatura|fatura (odeme )?talimat"), ("restoran", r"yemeksepeti|getir ?yemek|migros yemek|yemek siparis"),
    ("ulasim", r"lastik oteli"), ("sigorta", r"^(?!.*seyahat).*sigorta (harcama|sektor)"),
    ("diger", r"veteriner|petshop|petlebi|royal canin|^(bankkart genc ile )?(mobil temassiz|qr )|^ilk bonus kartin|yeni yil coskusu"),
)]
# Kampanya değil, kartın sürekli özelliği: süresi olsa bile her dönem yenilenen ayrıcalık, hizmet ya da puan kullanımı.
OZELLIK = re.compile(
    r"^paraf (premium|ailem) ?:(?!.*anadolu lezzet)|^paraf premium ile harcamalara %1|paraf premium'dan$|parafustu|paraf gunum|ispark'ta ucretsiz|"
    r"(havalimani|sabiha gokcen|galataport).*(gecis|fast ?track|lounge|buggy|\bvale\b|otopark)|ucretsiz buggy|vale harcama.*ayricalik|"
    r"yurt ?disi.*nakit iade|(mastercard|prestij|platinum|gold).*(duty free|yurt ?disi.*(indirim|otel|restoran))|"
    r"(puan|bonus|lira).{0,8}(lariniz|unuz|larinizi|unuzu)?i? .*(kullanin|harcama imkani)|sonradan jest lira ile|ekstrenin yarisini|nakit ihtiyacinizi taksit|"
    r"amazon prime uyeli|priceless deneyim|oncelikli bilet|hediye kahve ayricalig|^wings (ruya sehirler|seyahat saglik sigorta)|bankacilik islemlerinde ayrical")
# Bankaların kendi sektör adı yalnızca bir üst başlıksa (tek başına yanıltıcı) sayılmaz.
MARKET_HARIC = re.compile(r"yapi market\w*|cok katli magaza\w*")


def sade(s):
    s = (s or "").replace("İ", "i").replace("I", "i").lower().replace("i̇", "i")
    return s.translate(str.maketrans("çğıöşüâîû’", "cgiosuaiu'"))


def metin(h):
    h = re.sub(r"<(script|style|head|noscript|svg)\b[\s\S]*?</\1>", " ", h or "", flags=re.I)
    h = re.sub(r"</(p|li|div|h\d|tr)>|<br\s*/?>", " \n ", h, flags=re.I)
    h = html.unescape(re.sub(r"<[^>]+>", " ", h))
    h = re.sub(r"[ \t\r\xa0]+", " ", h)
    return re.sub(r"\s*\n\s*", "\n", h).strip()


def al(url, sn=25, deneme=2, js=False, dur=None, ek=None):
    """dur: bu işaret görülünce indirme kesilir (arşivi de içeren çok büyük sayfalar için)."""
    hata = None
    for i in range(deneme):
        try:
            r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "tr",
                                                     "Accept": "application/json" if js else "text/html,*/*", **(ek or {})})
            with urllib.request.urlopen(r, timeout=sn) as c:
                if dur:
                    b, d = bytearray(), dur.encode()
                    while d not in b[-70000:]:
                        x = c.read(65536)
                        if not x:
                            break
                        b += x
                    t = bytes(b).split(d)[0].decode("utf-8", "replace")
                else:
                    t = c.read().decode("utf-8-sig", "replace")
            return json.loads(t) if js else t
        except Exception as e:                       # ağ, HTTP, çözümleme: hepsi "bu kaynak okunamadı"
            hata = e
            time.sleep(1.5 * (i + 1))
    raise hata


# ---------- metinden bilgi çıkarma ----------
_AY = "|".join(AYLAR)
_GAY = r"(\d{1,2}) ?(?:(" + _AY + r"))?(?: ?(20\d\d))?"
ARALIK = re.compile(_GAY + r" ?[-–—] ?(\d{1,2}) ?(" + _AY + r") ?(20\d\d)")
SAYILI = re.compile(r"(\d{1,2})\.(\d{1,2})\.(20\d\d) ?[-–—] ?(\d{1,2})\.(\d{1,2})\.(20\d\d)")
KADAR = re.compile(r"(\d{1,2}) ?(" + _AY + r") ?(20\d\d)(?:'?\w{0,4})? (?:tarihine|gunune|saat [\d:.]+'?\w* ?)? ?(?:kadar|dahil)")


def _g(y, a, g):
    try:
        return dt.date(int(y), int(a), int(g)).isoformat()
    except ValueError:
        return None


def tarih(t):
    """Metindeki ilk geçerlilik aralığı: (başlangıç, bitiş). Bulunmazsa None."""
    s = sade(t)
    ad = []
    m = SAYILI.search(s)
    if m:
        ad.append((m.start(), _g(m[3], m[2], m[1]), _g(m[6], m[5], m[4])))
    m = ARALIK.search(s)
    if m:
        a2 = AYLAR.index(m[5]) + 1
        a1 = AYLAR.index(m[2]) + 1 if m[2] else a2
        y1 = int(m[3]) if m[3] else int(m[6]) - (1 if a1 > a2 else 0)
        ad.append((m.start(), _g(y1, a1, m[1]), _g(m[6], a2, m[4])))
    m = KADAR.search(s)
    if m:
        ad.append((m.start(), None, _g(m[3], AYLAR.index(m[2]) + 1, m[1])))
    ad = [x for x in ad if x[2] and (not x[1] or x[1] <= x[2])]
    return min(ad)[1:] if ad and all(x[0] != ad[0][0] for x in ad[1:]) else (ad[0][1:] if ad else (None, None))


def cumleler(t):
    c = []
    for p in (t or "").split("\n"):
        c += re.split(r"(?<=[a-zçğıöşü'\")!%][.!?]) +(?=[A-ZÇĞİÖŞÜ0-9\"'“])", p)
    return [x.strip(" •-*✅") for x in c if len(x.strip()) > 3]


KATIL = re.compile(r"hemen katil|kampanyaya katil|katilim sagla|katilarak|kampanyaya kaydol|kaydolan|kaydolmak|kaydolun"
                   r"|sms gonder|yazip \d{4}|kayit ol(?!mad)|katil\W* buton")
KATIL_YOK = re.compile(r"katilim (sarti|kosulu)? ?(gerekme|bulunma|yoktur)|katilima gerek yok|hemen faydalanabilirsiniz|kaydolma\w* gerek yok|otomatik olarak dahil")
TAVAN = re.compile(r"(?:en fazla|en cok|maksimum|azami|toplamda|toplam) (?:toplam |toplamda )?(\d[\d.,]*) ?(tl|mil puan|mil)"
                   r"( (?:jest lira|worldpuan|chip-para|parafpara|altin puan|puan|indirim|bonus|tk para))?")


# Yalnızca belirli kart ya da müşteri grubuna açık olanlar (başlıktan)
OZEL = [("Ticari kart", r"ticari|business|kurumsal|sirket"), ("Genç", r"genc"), ("Emekli", r"emekli"), ("Prestij", r"prestij"),
        ("Recycle Card", r"recycle card"), ("Ace Card", r"ace card"), ("Like Card", r"like card"), ("Yeni müşteri", r"basvur|ilk (kez|bankkart)|ilk cikar"),
        ("Troy", r"\btroy\b"), ("Mastercard", r"mastercard"), ("Visa", r"\bvisa\b")]
# Kampanya olmayan duyurular
DEGIL = re.compile(r"program guncelleme|limitini(zi)? art|dijital ekstre|tum odemeler wings|ucuran ayricalik|yukleme kolayligi|gelecege nefes")
KOTU = re.compile(r"kotuye|kotu niyet|suistimal|dahil olmayan|katilamaz|katilim bedeli|iptal|sona er|durdur|kabul etmis|uye isyeri|asil kart sahibi musteri|bayi")


def ozel(b):
    return next((a for a, d in OZEL if re.search(d, sade(b))), "")


def _sayi(x):
    x = re.sub(r"[^\d.,]", "", x).strip(".,")
    return float(re.sub(r"[.,](?=\d{3}(\D|$))", "", x).replace(",", ".") or 0)


_TT = r"(?<!\d)(?<!\d[.,])(\d{1,3}(?:[.,]\d{3})+(?!\d)|\d+)(?:,\d+)? ?-?(tl|₺|lira|usd|dolar|euro|eur)\b"
_ARA = r"(?<!\d)(?<!\d[.,])(\d{1,3}(?:[.,]\d{3})+(?!\d)|\d+)(?:,\d+)? ?(tl|₺|lira|usd|dolar|euro|eur)?\b"
ENAZ = [re.compile(x) for x in (
    _TT + r"\W{0,3}(?:ve|veya|ya da) (?:uzer|ust|fazla|daha fazla|kat)"                   # 3.500 TL ve üzeri, 1.000 TL ve katları
    r"|" + _ARA + r" ?(?:-|–|ile|ve) ?\d[\d.,]* ?(?:tl|₺|lira|usd|dolar|euro|eur)\W{0,3}(?:\w+ )?ara(?:si|sinda|sina|lig)",      # 1.000-500.000 TL arası
    _TT + r"\W{0,3}(?:(?:nin|yi|i) )?(?:uzeri|ustu|asan)",                               # 500 TL üzeri, 500 TL'nin üzerindeki
    r"(?:en az|minimum|asgari|min\.|alt limit\w*|alt tutar\w*)(?: \w+){0,3}?:? " + _TT,   # en az 2.000 TL
    _TT + r"\W{0,3}(?:\w+ )?alt limit",
    r"\bher " + _TT,                                                                     # her 1.000 TL harcamaya
    _TT + r"\W{0,3}(?:lik )?(?:tutar\w* )?(?:harcama|alisveris|odeme|yukleme|islem)\w*(?:a|e|da|de)\b")]
ENAZ_YOK = re.compile(r"sifre|limitsiz|arasi (?:gelir|ucret)|yillik gelir|kart ucreti|iptal|iade edil|ceza|komisyon|ornegin|ornek:|dahil degil|gecerli degil|yararlanama|faydalanama|taksitlendirilemez|kapsam disi|varli[gk]|basvuru")
ENAZ_IS = re.compile(r"harca|alisveris|odeme|islem|yukleme|rezervasyon|satin al|siparis|bilet|sepet|dolum|sarj|akaryakit|fatura|kira|police|taksit|urun|bagis")
_PB = {"usd": "USD", "dolar": "USD", "euro": "EUR", "eur": "EUR"}


def _enaz(d, s):
    b = []
    for m in d.finditer(s):
        g = [x for x in m.groups() if x]
        on, v = s[max(0, m.start() - 34):m.start()], _sayi(g[0])
        if v < 10 or re.search(r"(en fazla|en cok|maksimum|azami|varan|kadar) ?(toplam(?:da)? )?$", on):      # üst sınır
            continue
        b.append((v, _PB.get(g[1] if len(g) > 1 else "", "TL"), bool(re.search(r"\btoplam(?:da|i)?\b[^.,;]{0,22}$", on))))
    return b


def enaz(metinler):
    """En az harcama: ("3.500 TL" | "toplam 10.000 TL" | "", geçtiği cümle). Kademeli kampanyada en düşük basamak yazılır."""
    M = [(c, re.sub(r"(\d)\s+(?=\.\d{3})", r"\1", sade(c or ""))) for c in metinler]
    for i, (c, s) in enumerate(M):
        if ENAZ_YOK.search(s) or not ENAZ_IS.search(s):
            continue
        for k, d in enumerate(ENAZ):
            b = _enaz(d, s)
            if not b:
                continue
            if k == 0:                                   # basamaklar alt alta satırlardaysa hepsine bak
                j = max(n for n, (_, t) in enumerate(M) if t[:60] == s[:60])      # özet cümlesinin metindeki asıl yeri
                b += [x for x in _enaz(d, M[j][1]) if x[1] == b[0][1]]
                for _, t in M[j + 1:j + 7]:
                    e = [] if ENAZ_YOK.search(t) else _enaz(d, t)
                    if not e:
                        break
                    b += [x for x in e if x[1] == b[0][1]]
            v, p, t = min(b)
            return ("toplam " if t else "") + format(int(v), ",").replace(",", ".") + " " + p, kis(c, 260)
    return "", ""


def enaz_yaz(y, baslik, g=""):
    """Kaydın en az harcama alanlarını doldurur; cümle özette ya da başlıkta zaten varsa ikinci kez yazılmaz."""
    y["enaz"], m = enaz([y.get("oz") or "", baslik] + cumleler(g))
    y["enazM"] = "" if m in (y.get("oz") or "", kis(baslik, 260)) or (y.get("oz") or "").startswith(m[:80]) else m


def ayrinti(govde, baslik=""):
    """Kampanya metninden özet, katılım cümlesi, üst sınır ve tarih."""
    cs = cumleler(govde)
    r = {"oz": "", "kat": None, "katM": "", "tavan": "", "bas": None, "bit": None}
    bs = re.sub(r"\W", "", sade(baslik))
    aday = [c for c in cs if len(c) >= 45 and re.sub(r"\W", "", sade(c)) != bs
            and re.search(r"kampanya|indirim|taksit|puan|kazan|lira|firsat", sade(c))
            and not re.search(r"cerez|kvkk|aydinlatma metni|en az 3 karakter|kullanilabilecektir|yuklenecek|yansitilacak|sadece bireysel|yapilamamaktadir|ana sayfa >", sade(c))]
    aday = [c for c in aday if not re.search(r"hemen katil|kampanyaya katil|sms gonder", sade(c))]
    ana = [c for c in aday if tarih(c)[1] and re.search(r"kazan|indirim|taksit|sunul|yararlan|faydalan", sade(c))][:1] or [c for c in aday[:8] if re.search(r"kazan|indirim|taksit|sunul|yararlan|faydalan", sade(c))]
    if ana or aday:
        r["oz"] = kis((ana or aday)[0], 300)
    kc = [c for c in cs if len(c) >= 25 and not KOTU.search(sade(c))]
    yok = next((c for c in kc if KATIL_YOK.search(sade(c))), None)
    var = [c for c in kc if KATIL.search(sade(c))]
    nasil = [c for c in var if re.search(r"sms|buton|tusu|mobil|juzdan|yazip", sade(c))]
    if yok or var:
        r["kat"], r["katM"] = not yok, kis(yok or (nasil or var)[0], 220)
    tv = []
    for c in cs:
        s = sade(c)
        for m in re.finditer(r"en fazla|en cok|maksimum|azami", s):
            m = TAVAN.match(s, m.start())
            if m and not re.match(r"\W*(\w+ )?(harcama|alisveris|islem|tutar|ve uzeri)", s[m.end():]):
                tv.append((_sayi(m[1]), c[m.start(1):m.end()].strip(" .,") if len(s) == len(c) else m[0]))
    if tv:
        r["tavan"] = max(tv)[1]
    r["bas"], r["bit"] = tarih(govde)
    return r


def kis(s, n):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0] + "…"


# Başlıkta yalnız marka adı geçiyorsa: genel sözcükler ve bankanın kategorisi bir şey söylemediğinde bakılır.
MARKA = [(k, re.compile(d)) for k, d in (
    ("giyim", r"bershka|\bzara\b|massimo dutti|stradivarius|pull ?& ?bear|lefties|\boysho|jack ?& ?jones|\boxxo|ipekyol|\btwist'|\broman'|\bkip'|\bmavi'|\belle'|machka|faik sonmez|\bsuwen|\bpenti\b|hatemoglu|\bkigili|\bavva'|benetton|cacharel|\bdesa'|\bramsey|pierre cardin|skechers|yargici|zen pirlanta|golden rose|yves rocher|l'occitane|jo malone|under armour|samsonite|hemington|knitss|\becrou|eleventy|\bmaje'|\bsandro'|in-formal|zsa zsa|\bcivil'|ayyildiz'|\btroy'da"),
    ("ev", r"\bikea|\bdogtas|\bkelebek'|istikbal'|mondihome|\balfemo|\bidas'|\benplus|\bkoctas|english home|\bporland|modalife|\barcelik|\bschafer|konutkonfor|gurgencler"),
    ("market", r"\ba ?101\b|organik urun|zeytinlig|zeytinyag|glutensiz|portakal bahcem"),
    ("restoran", r"gastroclub"), ("seyahat", r"\bajet\b|europcar|\benterprise|\bjolly\b"),
    ("ulasim", r"\buber\b|yetkili servis|servis bakim|servis plan"), ("dijital", r"dizi, film|\blifebox|x ?premium|dizifilm"),
    ("eglence", r"\bdasdas\b|\bmasterpiece"), ("saglik", r"\bvitamin|dynavit|proteinocean|ozel beslenme"), ("egitim", r"novakid|english time|\bdefter"),
    ("elektronik", r"\bcasper|\bkiralarsin"), ("nakit", r"aninda kredi|\bkrediniz|kredi firsat|geri odemesiz avans"), ("fatura", r"ev internet"))]


def sektorler(baslik, banka="", oz=""):
    def bul(x):
        s = sade(x).replace("online alisveris/eglence", "online alisveris").replace("ev tekstili", "zuccaciye")
        s = re.sub(r"akaryakit/otomotiv|otomotiv ve akaryakit", "otomotiv", s)
        s = MARKET_HARIC.sub(lambda m: m[0].replace("market", "mrkt"), s).replace("yapi mrkt", "yapi sektor")
        return [k for k, d in SEKTOR if re.search(d, s)]
    b = sade(baslik)
    for k, d in TEK:
        if d.search(b):
            return [k]
    # Önce başlık: bankanın kategori adı ("Market ve Gıda , Cafe ve Restoranlar") yalnızca başlık bir şey söylemiyorsa kullanılır.
    return bul(baslik) or bul(re.sub(r"(?i)market ve gıda ?, ?(?=cafe)", "", banka)) or [k for k, d in MARKA if d.search(b)] or bul(oz)[:2] or ["diger"]


def ozellik(baslik):
    return bool(OZELLIK.search(sade(baslik)))


def tur(b):
    s = sade(b)
    if re.search(r"indirim|bedava|ucretsiz|hediye|iade", s):
        return "indirim"
    if re.search(r"jest ?lira|puan|chip-?para|parafpara|\bmil\b|tk para|\baltin\b", s):
        return "puan"
    return "taksit" if re.search(r"taksit|ertele", s) else "diger"


def parca(h, bas, son):
    """Sayfadan kampanya metnini ayır: bas'ın son geçtiği yerden son'lardan ilkine kadar."""
    i = h.find(bas)
    if i < 0:
        return ""
    e = [x for x in (h.find(s, i + len(bas)) for s in son) if x > 0]
    return h[i:min(e) if e else len(h)]


# ---------- kaynaklar: her biri [{id,b,u,bas,bit,bs}] döndürür ----------
def k_bankkart():
    r, gor = [], set()
    for n in range(1, 80):
        d = al("https://www.bankkart.com.tr/api/Campaigns/GetMoreShow?indexNo=%d&CategoryId=&cuzdan=&arsiv=&type=Bireysel" % n, js=True)
        l = d.get("Items") if isinstance(d, dict) else d
        yeni = [x for x in (l or []) if x["Id"] not in gor]
        if not yeni:
            break
        for x in yeni:
            gor.add(x["Id"])
            r.append({"id": str(x["Id"]), "b": x["Title"], "bas": (x.get("StartDate") or "")[:10] or None,
                      "bit": (x.get("EndDate") or "")[:10] or None,
                      "u": "https://www.bankkart.com.tr/kampanyalar/%s/%s" % (x["Category"]["SeoName"], x["SeoName"]),
                      "bs": " , ".join([x["Category"]["Title"]] + [s["Name"] for s in x.get("DetailSectors") or []])})
        time.sleep(.25)
    return r


def k_wings():
    r, gor, top = [], set(), None
    for n in range(1, 60):
        d = al("https://www.wingscard.com.tr/api/campaign/list?keyword=&sector=&category=&page=%d" % n, js=True)["data"]
        yeni = [x for x in (d.get("list") or []) + (d.get("overSoonList") or []) if x["id"] not in gor]
        if not yeni:
            break
        for x in yeni:
            gor.add(x["id"])
            if x.get("isActive"):
                r.append({"id": str(x["id"]), "b": x["title"], "bas": (x.get("startDate") or "")[:10] or None,
                          "bit": (x.get("endDate") or "")[:10] or None,
                          "u": "https://www.wingscard.com.tr" + x["url"], "bs": x.get("sector") or ""})
        time.sleep(.25)
    return r


def _bag(h, desen):
    r = {}
    for m in re.finditer(r'<a\b[^>]*href="(/kampanyalar/' + desen + r')"[^>]*>([\s\S]*?)</a>', h):
        t = re.search(r'title="([^"]+)"', m[2])
        b = (html.unescape(t[1]) if t else metin(m[2]).split("\n")[-1]).strip()
        h2 = re.search(r"<h2[^>]*>([\s\S]*?)</h2>", m[2])
        if h2:
            b = metin(h2[1])
        if b and m[1] not in r:
            r[m[1]] = re.sub(r"\s+", " ", b)
    return r


def k_vakif():
    r, son, n = {}, 1, 1
    while n <= son and n <= 40:
        h = al("https://www.vakifkart.com.tr/kampanyalar/sayfa/%d" % n)
        son = max([son] + [int(x) for x in re.findall(r'data-page="(\d+)"', h)])
        for u, b in _bag(h, r"[^\"/]+-\d+").items():
            r.setdefault(u, b)
        n += 1
        time.sleep(.25)
    return [{"id": u.rsplit("-", 1)[1], "b": b, "u": "https://www.vakifkart.com.tr" + u, "bas": None, "bit": None, "bs": ""} for u, b in r.items()]


def k_saglam():
    h = al("https://saglamkart.kuveytturk.com.tr/kampanyalar")
    return [{"id": u.rsplit("-", 1)[1], "b": b, "u": "https://saglamkart.kuveytturk.com.tr" + u, "bas": None, "bit": None, "bs": ""}
            for u, b in _bag(h, r"[^\"/]+-\d+").items()]


def k_bonus():
    # robots.txt /getcampaignlist/ servisini kapatıyor; yalnızca herkese açık kampanya sayfası okunur.
    h, r = al("https://www.bonus.com.tr/kampanyalar", sn=40), {}
    for m in re.finditer(r'<li\b[^>]*class="campaign-box[\s\S]*?</li>', h):
        x = m[0]
        u = re.search(r'href="(/kampanyalar/[^"/#?]+)"', x)
        b = re.search(r'<h2[^>]*campaign-box__title[^>]*>([\s\S]*?)</h2>', x)
        if not u or not b or u[1] in r:
            continue
        a = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', x.split(">")[0] + ">"))
        r[u[1]] = {"id": u[1].rsplit("/", 1)[1][:80], "b": re.sub(r"\s+", " ", metin(re.sub(r"<strong[^>]*>", " ", b[1]))), "u": "https://www.bonus.com.tr" + u[1],
                   "bas": None, "bit": None, "bs": a.get("sector", "").replace("-", " ") + " , " + a.get("brand", ""),
                   "ozel": "Paracard" if a.get("only-paracard") == "true" else "Genç" if a.get("bonus-genc") == "true" else "Taraftar" if a.get("bonus-taraftar") == "true" else ""}
    return list(r.values())


def k_maximum():
    # Sayfalar geçmiş kampanyaları da içerir (ana liste 16 MB); arşiv bölümü başlayınca okuma kesilir.
    def oku(yol):
        r = {}
        h = al("https://www.maximum.com.tr" + yol, sn=60, dur="campaignArchiveRpt")
        for x in h.split('itemprop="itemListElement"')[1:]:
            u = re.search(r'itemprop="url" content=[\'"]https://www\.maximum\.com\.tr(/kampanyalar/[^\'"#?]+)', x)
            b = re.search(r'itemprop="name" content="([^"]+)"', x)
            if u and b and "SÜRESİ BİTTİ" not in x and 'href="' + u[1] in x:
                r.setdefault(u[1], re.sub(r"\s+", " ", metin(b[1])))
        return h, r
    h, L = oku("/kampanyalar")
    bs = {}
    for s in dict.fromkeys(re.findall(r'href="(/kampanyalar/[a-z0-9-]+-kampanyalari)"', h)):      # sitenin kendi sektör sayfaları
        if s in L:
            continue
        try:
            for u in oku(s)[1]:
                bs.setdefault(u, []).append(s.rsplit("/", 1)[1].replace("-kampanyalari", "").replace("-", " "))
        except Exception:
            pass                                                # sektör sayfası okunamazsa başlıktan bulunur
        time.sleep(.25)
    return [{"id": u.rsplit("/", 1)[1][:80], "b": b, "u": "https://www.maximum.com.tr" + u, "bas": None, "bit": None,
             "bs": " , ".join(bs.get(u, []))} for u, b in L.items()]


# ON: hesap, kredi ve yatırım ürünleri kart kampanyası değildir; davet kodlular yalnızca yeni müşteriye açıktır.
ON_DEGIL = re.compile(r"alisveris kredi|mevduat|geldin faizi|hisse senedi|havale|\bfx\b|on'?a davet|^maximum kampanyasi")
ON_YENI = re.compile(r"kodu ile hemen on|davet kod|yeni on.?lu|yeni musteri")


def on_kredi(b, oz, g=""):
    """ON kampanyası yalnızca kredi kartında mı geçerli? Başlık ya da özet kartı söylüyorsa o, söylemiyorsa koşul metni (g) belirler; anlaşılmıyorsa None."""
    t, g = sade(b + " " + oz), sade(g or "")
    if "banka kart" in t:
        return False
    if "kredi kart" in t or "taksit" in t:                      # taksit yalnızca kredi kartında olur
        return True
    return "kredi kart" in g and "banka kart" not in g if g else None


def k_on():
    h, r = al("https://on.com.tr/kampanyalar", deneme=4), []
    for x in h.split("campaign-card")[1:]:
        b, p = re.search(r"<h2[^>]*>([\s\S]*?)</h2>", x), re.search(r'card-text[^>]*>([\s\S]*?)</p>', x)
        u = re.search(r'<a title="[^"]*" href="?(/[^"\s>]+)', x)
        if not b or not u:
            continue
        ad, oz, yol = metin(b[1]).replace("\n", " "), re.sub(r"^[’'\s]+", "", metin(p[1]).replace("\n", " ") if p else ""), html.unescape(u[1])
        t = sade(ad + " " + oz)
        if ON_DEGIL.search(t):
            continue
        sev = re.match(r"on (prime|prestige)\b", t)
        kaz = next((c for c in re.split(r"(?<=[a-zçğıöşü]!|[a-zçğıöşü][.?]) +", oz) if re.search(r"\d", c) and len(c) <= 125 and sade(c) not in sade(ad)), "")
        r.append({"id": yol.rsplit("/", 1)[1][:80], "b": ad.rstrip("! ") + ": " + kaz if kaz else ad, "u": "https://on.com.tr" + urllib.parse.quote(yol, safe="/%-._~"), "bas": None, "bit": None,
                  "bs": oz, "oz": kis(oz, 300), "ana": "https://on.com.tr/kampanyalar",
                  "ozel": "Yeni müşteri" if ON_YENI.search(t) else "ON " + sev[1].title() if sev else ""})
    return r


PARAF_KART = (("Paraf Premium", "ozel/paraf-premium"), ("Paraf Ailem", "bireysel/paraf-ailem"))
PARAF_AL = re.compile(r"indirim|parafpara|ucretsiz")
# kredi/ödeme özellikleri kampanya değildir; Paraf Günüm, ParafÜstü ve İSPARK kampanya sayfasından zaten geliyor
PARAF_ALMA = re.compile(r"avans|taksitlendir|temassiz|sigorta|one cikan|avantajlarini|paraf gunum|paraf ?ustu|ispark")


# Paraf'ın aylık kampanyaları: arama sonuçlarından derlenen, tarihli liste (data/paraf-arama.json). Robot yalnızca okur.
PARAF_ARAMA = DOSYA.with_name("paraf-arama.json")
PARAF_ESKI_GUN = 60        # liste bundan eskiyse bitiş tarihi bilinmeyen kayıtları artık gösterilmez


def paraf_arama(bugun=None):
    """(derleme tarihi, kayıtlar); dosya yoksa ya da bozuksa ("", [])."""
    try:
        o = json.loads(PARAF_ARAMA.read_text(encoding="utf-8"))
        gun = (dt.date.fromisoformat(bugun or dt.datetime.now(TR).date().isoformat()) - dt.date.fromisoformat(o["t"])).days
        r = []
        for x in o["items"]:
            if not x["u"].startswith("https://www.paraf.com.tr/") or not (x.get("bit") or gun <= PARAF_ESKI_GUN):
                continue
            r.append({"id": x["id"], "b": x["b"], "u": x["u"], "bas": x.get("bas"), "bit": x.get("bit"), "bs": "", "ozel": x.get("ozel", ""), "yerine": x.get("yerine", []),
                      "hazir": {**{a: x.get(a) or "" for a in ("oz", "katM", "tavan", "enaz", "enazM")}, "kat": x.get("kat"), "bas": None, "bit": None}, "ek": {"s": ["dijital"] if TEK[0][1].search(sade(x["b"])) else [x["s"]], "tur": x["tur"], "ara": True}})
        return o["t"], r
    except Exception as e:
        print("  paraf-arama.json okunamadı: %s" % str(e)[:120])
        return "", []


def k_paraf():
    # paraf.com.tr otomatik okumaya kapalı; Halkbank'ın kendi sayfalarındaki Paraf fırsatları ve elle derlenen liste alınır (eksik olabilir: KISMI).
    h, r = al("https://www.halkbank.com.tr/tr/bireysel/kampanyalar"), {}
    for x in h.split('class="cmp-teaser"')[1:]:
        b, p = re.search(r'cmp-teaser__title[^>]*>([\s\S]*?)</h\d>', x), re.search(r'cmp-teaser__description">([\s\S]*?)</div>', x)
        u = re.search(r'href="(/tr/bireysel/kampanyalar/[^"]+)"', x)
        if b and u and "paraf" in sade(metin(b[1]) + " " + (metin(p[1]) if p else "")):
            r.setdefault(u[1], {"id": u[1].rsplit("/", 1)[1][:80], "b": metin(b[1]), "u": "https://www.halkbank.com.tr" + u[1], "bas": None, "bit": None, "bs": "",
                                "oz": metin(p[1]) if p and re.search(r"\d", metin(p[1])) else ""})
    for ad, yol in PARAF_KART:                       # kart sayfalarındaki sürekli ayrıcalıklar; ayrı ayrıntı sayfaları yok ("tam")
        u = "https://www.halkbank.com.tr/tr/bireysel/kartlar/kredi-kartlari/" + yol
        try:
            h = al(u)
        except Exception as e:
            if getattr(e, "code", 0) == 404:                        # sayfa kaldırılmışsa öbürleri yine listelensin
                continue
            raise
        for x in h.split('class="cmp-teaser"')[1:]:
            b, p = re.search(r'cmp-teaser__title[^>]*>([\s\S]*?)</h\d>', x), re.search(r'cmp-teaser__description">([\s\S]*?)</div>', x)
            b, p = metin(b[1]) if b else "", metin(p[1]) if p else ""
            if not b or not PARAF_AL.search(sade(b + " " + p)) or PARAF_ALMA.search(sade(b)):
                continue
            k = "%s-%s" % (yol.rsplit("/", 1)[1], re.sub(r"[^a-z0-9]+", "-", sade(b)).strip("-"))
            y = re.sub(r"^%s ?(ile|i̇le|’ın|'ın)? " % ad, "", b, flags=re.I)
            z = re.sub(r"^%s( kartınız)? ile " % ad, "", p)              # kazanç başlıkta yazmıyorsa cümlesi eklenir
            z = "" if re.search(r"\d", b) or not re.search(r"\d", z) else z[:1].replace("i", "İ").upper() + z[1:]
            r.setdefault(k, {"id": k[:80], "b": "%s: %s" % (ad, z if z and sade(z).startswith(sade(y)) else y + (" – " + z if z else "")), "u": u,
                             "bas": None, "bit": None, "bs": "", "oz": p, "tam": True})
    a = paraf_arama()[1]
    yer = {i for x in a for i in x["yerine"] if not x["bit"] or x["bit"] >= dt.datetime.now(TR).date().isoformat()}       # aynı ayrıcalığın ayrıntılı kaydı varsa kısa kaydı yazılmaz
    return a + [x for x in r.values() if x["id"] not in yer]


# Listesi eksik olan kaynaklar (uygulama bunu kullanıcıya söyler) ve sık istekte bağlantıyı kesen siteler (tek tek, aralıklı okunur)
KISMI = {"paraf"}
YAVAS = {"on"}
YAVAS_SN = 300        # böyle bir kaynağın ayrıntı sayfalarına ayrılan en uzun süre; kalanlar sonraki taramada okunur
SURE_SN = 840         # öteki kaynaklar için süre; iş 20. dakikada kesilirse hiçbir şey kaydedilmez


class Ertele(Exception):
    pass


# ---------- hesap bankaları: banka müşterisine açık kampanyalar (kredi kartı şart olmayanlar da içinde) ----------
HESAP = re.compile(r"banka kart|hesap kart|debit|bankamatik kart|encard|vov kart|paracard|para kart")
HARIC = re.compile(r"dahil degil|gecerli degil|\bharic|kapsam disi|yararlanama|faydalanama|dahil edilme|(?:dahil|gecerli) olma(?:yan|z|dig)|degerlendirilme|kazandirma|islem veri|birlestiril")   # son ikisi: veri izni ve "birleştirilemez" cümleleri şart anlatmaz
KREDI = re.compile(r"kredi kart\w*(?:'?n?[iı]z)?(?:'?y?l[ae]\b|'?[dt]an\b| ile\b| uzerinden| kullan| bulunma| bulunan| sahi[bp]| basvuru| hesap ozet| sahiplerine)|bireysel kredi kart|bonus kart|maximum (?:ozellikli )?kart|kredi kartlarinda gecerli")
BIRIKIM = re.compile(dict(SEKTOR)["birikim"])
BORC = re.compile(r"\b(?<!yapi )(?<!yapi ve )kredi(?:si|niz|sine|leri)?\b(?! kart)|(?:avans|esnek|ek) hesap")     # kredi ve kredili hesap: kart gerekmez
YENI = re.compile(r"musteri(?:miz|si)? ol(?:un|an|up)|yeni musteri|ilk (?:kez|defa) [^.]{0,40}(?:musteri|kredili)|kod\w* (?:ile )?[^.]{0,30}(?:kredili|finansli|musteri)|finansli ol|bankali ol(?:an|un)|tanisma faiz|hos ?geldin")
TANIT = re.compile(r"davet|onerin|tavsiye")                       # mevcut müşterinin yakınını getirmesi: yeni müşteri kampanyası değil
TICARI = re.compile(r"esnaf|\bkobi\b|tuzel|firma|ticari|sirketim|isletme|e-?fatura")


def kredi_mi(b, oz, g="", prog=False):
    """Kampanya için kredi kartı şart mı? True: şart, False: hesap ya da banka kartı yeterli, None: metin okunamadı, bilinmiyor.
    prog: kredi kartı programının kendi sitesi (Bonus, Maximum, World, QNB Card); orada aksi yazmıyorsa kredi kartı şarttır."""
    t = sade(b + " . " + oz)
    if HESAP.search(t):
        return False
    if "kredi kart" in t or re.search(r"taksit(?!li (?:avans|ek) hesap)", t):
        return True
    if BIRIKIM.search(t) or TANIT.search(t) or BORC.search(t):
        return False
    if not g:
        return None
    haric = False
    for c in map(sade, cumleler(g)):
        if HESAP.search(c):
            if not HARIC.search(c):
                return False
            haric = haric or "dahil" in c or "gecerli" in c or "haric" in c
    g = sade(g)
    return haric or bool(KREDI.search(g)) or (prog or bool(re.search(r"bankkart lira|worldpuan", g)))


def _grup(b, oz=""):
    t = sade(b + " . " + oz)
    return "Ticari" if TICARI.search(t) else "Yeni müşteri" if YENI.search(t) and not TANIT.search(t) else ""


def _tr(g):
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(20\d\d)", g or "")
    return _g(m[3], m[2], m[1]) if m else None


def _acik(ad, oz):
    """Başlık kazancı söylemiyorsa (rakam yoksa) bankanın kısa açıklaması eklenir."""
    ad, oz = re.sub(r"\s+", " ", metin(html.unescape(ad))).strip(), re.sub(r"\s+", " ", metin(html.unescape(oz))).strip()
    return ad.rstrip("! .") + ": " + oz if oz and re.search(r"\d", oz) and not re.search(r"\d", ad) and len(oz) <= 130 else ad


def k_dinamik():
    h, r = al("https://www.ziraatdinamik.com.tr/tr/kendim-icin/kampanyalar"), {}
    for t in re.findall(r'\{"ID":\d+,"Title":.*?"EndDate":"[^"]*"[^{}]*\}', h):
        x = json.loads(t)
        b, oz = _acik(x["Title"], x.get("Text") or ""), metin(html.unescape(x.get("Text") or ""))
        r[x["ID"]] = {"id": str(x["ID"]), "b": b, "u": "https://www.ziraatdinamik.com.tr" + urllib.parse.quote(x["Url"], safe="/%-._~"), "bas": None, "bit": x["EndDate"][:10] or None,
                      "bs": oz, "oz": kis(oz, 300), "ozel": "Dinamik Plus" if "pluslilar" in sade(b + oz) else _grup(b, oz)}
    return list(r.values())


def k_enpara():
    h = al("https://www.enpara.com/kampanyalar")
    return [{"id": u[:80], "b": re.sub(r"[\u200b\s]+", " ", html.unescape(b)).strip(), "u": "https://www.enpara.com/kampanyalar/" + u, "bas": None, "bit": None, "bs": "", "ozel": _grup(html.unescape(b))}
            for u, b in dict(re.findall(r'campaign-item"\s+href="kampanyalar/([\w-]+)"\s+title="([^"]+)"', h)).items()]


ISBANK = ["", "/bankamatik-karti-kampanyalari", "/iscep-kampanyalari", "/ispay-kampanyalari", "/iste-maasa-ozel", "/emeklilere-ozel", "/fatura-kampanyalari", "/bireysel-emeklilik",
          "/bireysel-kredi-kampanyalari", "/diger-kampanyalar", "/is-black-ayricaliklari"]         # sonuncusu üyelere özel: ana listeden ayıklamak için okunur


def k_isbank():
    r = {}
    for s in ISBANK:
        h = al("https://www.isbank.com.tr/kampanyalar" + s)
        for u, b, g in re.findall(r'<a href="/kampanyalar/([^"]+)"[^>]*class="kamp_card33Url">[\s\S]*?kamp_card33Title">([\s\S]*?)</div>[\s\S]*?labelCardDate33">(.*?)</span>', h):
            b = re.sub(r"\s+", " ", metin(b)).strip()
            x = r.setdefault(u, {"id": u[:80], "b": b, "u": "https://www.isbank.com.tr/kampanyalar/" + urllib.parse.quote(u, safe="/%-._~"), "bas": None, "bit": _tr(g), "bs": "", "ozel": _grup(b)})
            if s.startswith("/is-black"):
                x["black"] = True
            elif s.startswith("/emekli") and not x["ozel"]:
                x["ozel"] = "Emekli"
        time.sleep(.25)
    return [x for x in r.values() if not x.get("black")]


def k_garanti():
    h = al("https://www.garantibbva.com.tr/kampanyalar").split("Geçmiş Kampanyalar")[0]
    r = {}
    for x in h.split('class="card__griditem"')[1:]:
        u, b = re.search(r'href="[^"]*garantibbva\.com\.tr/kampanyalar/([\w-]+)"', x), re.search(r'card-title">([\s\S]*?)</p>', x)
        oz = re.search(r'class="rich-text">([\s\S]*?)</div>', x)
        if u and b:
            ad, oz = re.sub(r"\s+", " ", metin(b[1])).strip(), re.sub(r"\s+", " ", metin(oz[1])).strip() if oz else ""
            r[u[1]] = {"id": u[1][:80], "b": ad, "u": "https://www.garantibbva.com.tr/kampanyalar/" + u[1], "bas": None, "bit": None, "bs": oz, "oz": kis(oz, 300), "ozel": _grup(ad, oz)}
    return list(r.values())


def k_getir():
    h = al("https://www.getirfinans.com/kampanyalar/")
    r = []
    for x in h.split('href="/kampanyalar/')[1:]:
        b, g = re.search(r"<h5[^>]*>([\s\S]*?)</h5>", x), re.search(r"son gün:([^<]*)", x)
        if b and g and x.index('"') > 3:
            ad = metin(b[1]).replace("\n", " ")
            r.append({"id": x[:x.index('"')].strip("/")[:80], "b": ad[:1].replace("i", "İ").upper() + ad[1:], "u": "https://www.getirfinans.com/kampanyalar/" + x[:x.index('"')], "bas": None, "bit": tarih(g[1] + " tarihine kadar")[1], "bs": "", "ozel": _grup(ad)})
    return r


def k_alternatif():
    h = al("https://www.alternatifbank.com.tr/kampanyalar")
    r = []
    for x in h.split("<ab-campaign-card")[1:]:
        u, b, g = re.search(r'href="/kampanyalar/([^"]+)"', x), re.search(r'campaign-card-title">([\s\S]*?)</h3>', x), re.search(r'class="footer"><p[^>]*>([^<]*)', x)
        if u and b:
            ad, (bas, bit) = re.sub(r"\s+", " ", metin(b[1])).strip(), tarih(g[1] if g else "")
            r.append({"id": u[1][:80], "b": ad, "u": "https://www.alternatifbank.com.tr/kampanyalar/" + u[1], "bas": bas, "bit": bit, "bs": "", "ozel": _grup(ad)})
    return r


def _sayfali(url, en=40):
    """Magiclick altyapılı sitelerin kampanya listesi: sayfa numarası başlıkta gönderilir."""
    r, n = {}, 1
    while n <= en:
        d = al(url, deneme=4, js=True, ek={"Page": str(n)})
        yeni = [x for x in d.get("Items") or [] if (x.get("NodeID") or x.get("Id")) not in r]
        if not yeni:
            break
        r.update({x.get("NodeID") or x["Id"]: x for x in yeni})
        if len(r) >= (d.get("TotalItems") or 0):
            break
        n += 1
        time.sleep(.25)
    return r


def k_qnb():
    r = []
    for i, x in _sayfali("https://www.qnbcard.com.tr/api/Campaigns?isArchived=false").items():
        ad = re.sub(r"\s+", " ", metin(x["Title"])).strip()
        r.append({"id": "k%s" % i, "b": ad, "u": "https://www.qnbcard.com.tr/kampanyalar/" + x["SeoProperty"]["Name"], "bas": None, "bit": None, "bs": "", "govde": metin(x.get("Content")), "ozel": _grup(ad)})
    var = {_ad(x["b"]) for x in r}
    for i, x in _sayfali("https://www.qnb.com.tr/api/Campaigns?isArchived=false").items():
        ad, bit = re.sub(r"\s+", " ", metin(x["Title"])).strip(), (x.get("EndDate") or "")[:10]
        if _ad(ad) not in var:
            r.append({"id": "b%s" % i, "b": ad, "u": "https://www.qnb.com.tr/kampanyalar/" + x["CampaignUrl"], "bas": (x.get("StartDate") or "")[:10] or None, "bit": bit if bit < "2100" else None, "bs": "",
                      "govde": metin(x.get("Content")), "ozel": _grup(ad + " " + ((x.get("Category") or {}).get("Title") or ""))})
    return r


def k_ykb():
    h, r = al("https://www.yapikredi.com.tr/kampanyalar/bireysel"), {}
    for u, b in re.findall(r'<a href="/kampanyalar/bireysel/([^"]+)">\s*<h2[^>]*>([\s\S]*?)</h2>', h):
        ad = re.sub(r"\s+", " ", metin(b)).strip()
        r[u] = {"id": u[:80], "b": ad, "u": "https://www.yapikredi.com.tr/kampanyalar/bireysel/" + u, "bas": None, "bit": None, "bs": "", "ozel": _grup(ad)}
    if not r:
        raise RuntimeError("liste boş geldi")
    for i, x in _sayfali("https://www.worldcard.com.tr/api/campaigns").items():
        ad, oz = re.sub(r"\s+", " ", metin(x["PageTitle"] or x["Title"])).strip(), re.sub(r"\s+", " ", metin(x["Title"])).strip()
        r[i] = {"id": "w%s" % i, "b": ad, "u": urllib.parse.quote(x["Url"], safe=":/%-._~!"), "bas": (x.get("StartDate") or "")[:10] or None, "bit": (x.get("EndDate") or "")[:10] or None, "bs": "", "oz": kis(oz, 300), "ozel": _grup(ad, oz)}
    return list(r.values())


KAYNAK = [
    # anahtar, ad, liste, ayrıntıda metnin başladığı işaret(ler), bittiği işaretler
    ("bankkart", "Bankkart", "Ziraat Bankası", k_bankkart, ["Kampanya Koşulları"], ["<footer", "Benzer Kampanyalar", "Diğer Kampanyalar</"]),
    ("world", "VakıfBank World", "VakıfBank", k_vakif, ["<h1", "breadcrumb"], ["mainKampanyalarDesk", "<footer"]),
    ("wings", "Wings", "Akbank", k_wings, ["Kampanya Detayları"], ["<footer", "app-footer", "Diğer Kampanyalar"]),
    ("saglam", "Sağlam Kart", "Kuveyt Türk", k_saglam, ["<h1", "breadcrumb"], ["<footer"]),
    ("bonus", "Bonus", "Garanti BBVA", k_bonus, ["KATILMAK İÇİN", "<h1"], ["İLGİNİZİ ÇEKEBİLECEK", "<footer"]),
    ("maximum", "Maximum", "İş Bankası", k_maximum, ["<h1", "breadcrumb"], ["Geçmiş Kampanyalarımız", "<footer"]),
    ("on", "ON", "Burgan Bank", k_on, ["<div id=main-html-content"], ["Kazandıran Dünyasında", "<footer"]),
    ("paraf", "Paraf", "Halkbank", k_paraf, ["Kampanya Detayları"], ["<footer"]),
    ("dinamik", "Ziraat Dinamik", "Ziraat Dinamik", k_dinamik, ["Kampanya Geçerlilik Tarihi", "<h1"], ["<footer"]),
    ("enpara", "Enpara", "Enpara Bank", k_enpara, ["Geçerlilik tarihi", "<h1"], ["Ayın Enparalıları", "<footer"]),
    ("isbank", "İş Bankası", "İş Bankası", k_isbank, ["<h1"], ["<footer"]),
    ("garanti", "Garanti BBVA", "Garanti BBVA", k_garanti, ["<h1"], ["Faydalı Linkler", "<footer"]),
    ("getir", "getirfinans", "Fibabanka", k_getir, ["<h1"], ["getirfinans'ı indir!", "<footer"]),
    ("alternatif", "Alternatif Bank", "Alternatif Bank", k_alternatif, ["<h1"], ["Diğer Kampanyalar", "<footer"]),
    ("qnb", "QNB", "QNB", k_qnb, ["<h1"], ["<footer"]),
    ("ykb", "Yapı Kredi", "Yapı Kredi", k_ykb, ["<h1"], ["Öne Çıkan Kampanyalar", "YAPI KREDİ MOBİL İNDİR", "<footer"]),
]
BANKA = {"dinamik", "enpara", "isbank", "garanti", "getir", "alternatif", "qnb", "ykb"}       # hesap bankaları; uygulamada "Bankalarım" grubunda
KART_TUR = BANKA | {"bonus", "maximum"}                 # kredi kartı şartı koşul metninden aranan kaynaklar


def zengin(oz, y, g, metin_once=False):
    """Bankanın listedeki kısa özeti varsa: tutar ya da oran içeren ilk özeti seç; üst sınırı "300 TL'ye varan" ifadesinden de al."""
    tl = [c for c in cumleler(g) if re.search(r"\d+ ?(tl|adet)|%\d|\d taksit", sade(c)) and re.search(r"iade|indirim|taksit|hediye|kazan", sade(c)) and len(c) >= 25]
    aday = ([y["oz"], oz] if metin_once else [oz, y["oz"]]) + tl
    if y["kat"] and (not re.search(r"hemen katil|buton|sms|yazip", sade(y["katM"])) or "pazarlama izni" in sade(y["katM"])):       # kod/izin cümlesi katılım şartı sayılmaz
        y["kat"], y["katM"] = None, ""
    y["oz"] = kis(next((c for c in aday if c and re.search(r"\d", c)), oz or y["oz"]), 300)
    v = re.search(r"(\d[\d.]*) ?TL.{0,2}(?:ye|ya) varan", oz)
    if v and (not y["tavan"] or _sayi(v[1]) > _sayi(y["tavan"].split(" ")[0])):
        y["tavan"] = v[1] + " TL"


def tarih_duz(t):
    """"01.12.2026 00:01 ile 31.12.2026 23:59" -> "1 Aralık 2026 - 31 Aralık 2026" (saatler atılır)."""
    ay = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    t = re.sub(r"\b(\d{1,2})[./](0?[1-9]|1[0-2])[./](20\d\d)\b", lambda m: "%d %s %s" % (int(m[1]), ay[int(m[2]) - 1], m[3]), t)
    a = "|".join(ay)
    t = re.sub(r"((?:%s)(?: 20\d\d)?),?(?: saat)? \d{1,2}:\d\d(?::\d\d)?" % a, r"\1", t)
    return re.sub(r"((?:%s)(?: 20\d\d)?) ?(?:ile|[-–—]) ?(?=\d{1,2} (?:%s))" % (a, a), r"\1 - ", t)


def govde_al(url, bas, son):
    h = al(url, dur="Geçmiş Kampanyalarımız") if "maximum.com.tr" in url else al(url, sn=12) if "//on.com.tr" in url else al(url)
    for b in bas:
        p = parca(h, b, son)
        if len(metin(p)) > 80:
            t = tarih_duz(metin(p)) if "//on.com.tr" in url else metin(p)
            if "garantibbva.com.tr" in url:                                     # sayfada aynı kampanyanın eski yılları da duruyor
                t = re.split(r"\n[^\n]+ I \d{1,2} [^\n]*20\d\d", t)[0]
            m = re.search(r"KAMPANYA BAŞLANGIÇ VE BİTİŞ\s*([^\n]+)", t)     # Bonus: geçerlilik en altta ayrı satırda
            return m[1] + "\n" + t if m else t
    return ""


def _ad(s):
    return re.sub(r"\W", "", sade(metin(html.unescape(s))))[:60]


def tara(eski, bugun):
    ek = {(x["k"], x["id"]): x for x in eski.get("items", [])}
    def bir(K):
        k, ad, banka, liste, bas, son = K
        items, kaynak = [], []
        onceki = next((x for x in eski.get("kaynak", []) if x["k"] == k), {})
        try:
            l = liste()
            if not l:
                raise RuntimeError("liste boş geldi")
            l = [x for x in l if not DEGIL.search(sade(x["b"]))]
        except Exception as e:
            kal = [x for x in ek.values() if x["k"] == k and (not x["bit"] or x["bit"] >= bugun)]
            items += kal
            kaynak.append({"k": k, "ad": ad, "banka": banka, "ok": False, "n": len(kal), "t": onceki.get("t")})
            if k in KISMI:
                kaynak[-1].update({"kismi": True, "arama": onceki.get("arama") or ""})
            if k in BANKA:
                kaynak[-1]["hes"] = True
            print("  %-9s OKUNAMADI: %s (eski kayıt: %d)" % (k, str(e)[:120], len(kal)))
            return items, kaynak

        adlar = {_ad(x["b"]) for x in l}

        son_an, ard = time.monotonic() + (YAVAS_SN if k in YAVAS else SURE_SN), [0]       # ard: art arda okunamayan sayfa

        def isle(x):
            if x["bit"] and x["bit"] < bugun:
                return None
            o, g = ek.get((k, x["id"])), ""
            taze = o and o.get("g") and o["b"] == kis(metin(html.unescape(x["b"])), 160) and (dt.date.fromisoformat(bugun) - dt.date.fromisoformat(o["g"])).days < YENILE_GUN and "enaz" in o
            if taze and k == "on" and "krd" not in o and on_kredi(x["b"], x["oz"]) is None:       # kart türü yalnızca koşul metninden anlaşılıyor
                taze = False
            if taze and k in KART_TUR and "krd" not in o and kredi_mi(x["b"], x.get("oz") or "") is None:
                taze = False
            if x.get("tam"):
                y = {"oz": x["oz"], "kat": None, "katM": "", "tavan": "", "bas": None, "bit": None, "g": bugun}
                enaz_yaz(y, x["b"])
            elif "hazir" in x:
                y = {**x["hazir"], "g": bugun}
            elif taze:
                y = {a: o.get(a) for a in ("oz", "kat", "katM", "tavan", "enaz", "enazM", "g")}
                y["bas"], y["bit"] = o["bas"], o["bit"]
            else:
                try:
                    if time.monotonic() > son_an or ard[0] >= 5:
                        raise Ertele("sonraki taramada okunacak")
                    g = x["govde"] if "govde" in x else govde_al(x["u"], bas, son)
                    ard[0] = 0
                    y = ayrinti(g, x["b"])
                    if "oz" in x:
                        zengin(x["oz"], y, g, k in KISMI)
                    enaz_yaz(y, x["b"], g)
                    y["g"] = bugun if g else None
                    if "govde" not in x:
                        time.sleep(1.5 if k in YAVAS else .2)
                except Exception as e:
                    if getattr(e, "code", 0) == 404 and x.get("ana"):       # listede var ama kendi sayfası kaldırılmış
                        x["u"] = x["ana"]
                    elif k in YAVAS and not isinstance(e, Ertele):
                        ard[0] += 1
                        time.sleep(1.5)
                    y = {a: (o or {}).get(a) for a in ("oz", "kat", "katM", "tavan", "enaz", "enazM", "bas", "bit")}
                    y["g"] = None
            if y["oz"] and _ad(y["oz"]) in adlar - {_ad(x["b"])}:       # sayfadaki "diğer kampanyalar" kutusundan gelmiş; bu kampanyanın metni değil
                y["oz"] = y["enaz"] = y["enazM"] = ""
            r = {"k": k, "id": x["id"], "b": kis(metin(html.unescape(x["b"])), 160), "u": x["u"],
                 "bas": x["bas"] or y["bas"], "bit": x["bit"] or y["bit"],
                 "ozel": ozel(x["b"]) or x.get("ozel", ""), "s": sektorler(x["b"], x["bs"], y["oz"] or ""), "tur": tur(x["b"] + " " + (x["oz"] or y["oz"] or "" if "oz" in x else "")),
                 "oz": y["oz"] or x.get("oz") or "", "kat": y["kat"], "katM": y["katM"] or "", "tavan": y["tavan"] or "", "g": y["g"]}
            if y.get("enaz") is not None:                # alanı hiç okunmamış kayıtta anahtar yazılmaz; sonraki taramada okunur
                r["enaz"], r["enazM"] = y["enaz"], y.get("enazM") or ""
            if k == "on":
                kr = on_kredi(x["b"], x["oz"], g)
                if kr is None:
                    kr = (o or {}).get("krd")
                if kr is not None:
                    r["krd"] = kr
            if k in KART_TUR:
                kr = kredi_mi(x["b"], x.get("oz") or "", g, k in ("bonus", "maximum") or bool(re.match(r"[wk]\d+$", x["id"])))
                if kr is None:
                    kr = (o or {}).get("krd")
                if kr is not None:
                    r["krd"] = kr
            if ozellik(r["b"]):
                r["of"] = True
            r.update(x.get("ek") or {})
            return None if r["bit"] and r["bit"] < bugun else r
        with ThreadPoolExecutor(1 if k in YAVAS else 4) as p:
            yeni = [x for x in p.map(isle, l) if x]
        items += yeni
        kaynak.append({"k": k, "ad": ad, "banka": banka, "ok": True, "n": len(yeni), "t": dt.datetime.now(TR).isoformat(timespec="minutes")})
        if k in KISMI:
            kaynak[-1].update({"kismi": True, "arama": paraf_arama()[0]})
        if k in BANKA:
            kaynak[-1]["hes"] = True
        print("  %-9s liste %3d · güncel %3d · tarihli %3d · katılım bilgili %3d · üst sınırlı %3d · alt sınırlı %3d · metni boş %d" % (
            k, len(l), len(yeni), sum(bool(x["bit"]) for x in yeni), sum(x["kat"] is not None for x in yeni),
            sum(bool(x["tavan"]) for x in yeni), sum(bool(x.get("enaz")) for x in yeni), sum(not x["oz"] for x in yeni)))
        return items, kaynak

    with ThreadPoolExecutor(len(KAYNAK)) as p:      # her kaynak ayrı site; aynı anda okunur
        s = list(p.map(bir, KAYNAK))
    items, kaynak = [x for a, _ in s for x in a], [x for _, b in s for x in b]
    mx = {_ad(x["b"]) for x in items if x["k"] == "maximum"}          # aynı kampanya bankanın iki sitesinde birden
    items = [x for x in items if x["k"] != "isbank" or _ad(x["b"]) not in mx]
    for y in kaynak:
        y["n"] = sum(x["k"] == y["k"] for x in items)
    items.sort(key=lambda x: (x["bit"] or "9999", x["k"], x["b"]))
    return {"v": 1, "t": dt.datetime.now(TR).isoformat(timespec="minutes"), "kaynak": kaynak, "items": items}


def main():
    try:
        eski = json.loads(DOSYA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        eski = {}
    y = tara(eski, dt.datetime.now(TR).date().isoformat())
    if not any(x["ok"] for x in y["kaynak"]):
        print("Hiçbir kaynak okunamadı; dosyaya dokunulmadı.")
        return 1
    if "--dry-run" not in sys.argv:
        DOSYA.write_text(json.dumps(y, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print("Toplam %d kampanya" % len(y["items"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
