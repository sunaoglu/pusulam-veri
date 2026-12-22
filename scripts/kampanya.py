#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pusulam · kart kampanyaları toplayıcısı (yalnızca standart kütüphane)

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
    ("sarj", r"elektrikli (arac )?sarj|sarj istasyon|\btrugo\b|\bzes\b|\besarj\b|voltrun"),
    ("akaryakit", r"akaryakit|otogaz|\bshell\b|\bopet\b|petrol ofisi|\bbp\b|aytemiz|total ?energies|lukoil|\benyakit\b"),
    ("market", r"market|bizimtoptan|\bgida\b|migros|carrefour|\bgetir|macrocenter|kasap"),
    ("restoran", r"restoran|yeme icme|\bcoffy|domino|\bkafe|\bcafe|kahve|yemeksepeti|fast ?food|pastane|starbucks|\byemek\b"),
    ("giyim", r"giyim|ayakkabi|\bmoda\b|tekstil|kozmetik|aksesuar|\bcanta|kuyum|optik|\bsaat\b|mucevher|waikiki|koton|beymen|altinyildiz|divarese|vakko|\bnetwork\b|wcollection|farfetch|\bspor(da|cu)?\b(?! kulub| saray)"),
    ("eticaret", r"e-?ticaret|trendyol|pazarama|hepsiburada|amazon|pttavm|\bn11\b|online alisveris"),
    ("elektronik", r"elektronik|telekom|iletisim|teknoloji|bilgisayar|notebook|telefon|monster|mediamarkt|\bvatan\b|\bvatan\'|turkcell pasaj|incehesap"),
    ("ev", r"mobilya|dekorasyon|beyaz esya|ev alet|yapi (market|sektor)|nalbur|iklimlendirme|klima|vaillant|baymak|daikin|demirdokum|alarko|mitsubishi electric|\bmiele|karaca\b|korkmaz|pasabahce|yatsan|\byatak\b|dayanikli tuketim|zuccaciye|ev tekstil|\btefal|\byatas|lazzoni"),
    ("seyahat", r"turizm|seyahat|havayol|hava yol|ucak|\botel|tatil|\btur\b|holiday|travel|duty free|arac kirala|rent a car|windy car|havalimani|lounge|\besim|yurt ?disi|obilet"),
    ("saglik", r"saglik|hastane|eczane|\bdis\b|medikal"),
    ("egitim", r"egitim|\bokul|kirtasiye|\bkitap|idefix|\bd&r\b|kurs\b|universite"),
    ("sigorta", r"sigorta|emeklilik|kasko"),
    ("fatura", r"fatura|otomatik odeme|odeme talimat|\bvergi|\bmtv\b|kamu odeme|\bsgk\b"),
    ("eglence", r"sinema|bubilet|\bpasso\b|biletix|istanbul modern|\bkonser|tiyatro|eglence|\boyun|hobi|muze|netflix|spotify|kultur"),
    ("ulasim", r"\blastik|otomotiv|renault|arac servis|goodyear|michelin|pirelli|petlas|continental|yedek parca|arac bakim|toplu tasima|ulasim kart|oto yikama|e-vinyet|otoyol|ekspertiz|otopark|\bvale\b|istanbul ?kart|otobus"),
    ("nakit", r"nakit avans|taksitli avans|ihtiyac kredi"),
]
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


def al(url, sn=25, deneme=2, js=False, dur=None):
    """dur: bu işaret görülünce indirme kesilir (arşivi de içeren çok büyük sayfalar için)."""
    hata = None
    for i in range(deneme):
        try:
            r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "tr",
                                                     "Accept": "application/json" if js else "text/html,*/*"})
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
                    t = c.read().decode("utf-8", "replace")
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


def sektorler(baslik, banka="", oz=""):
    def bul(x):
        s = sade(x).replace("online alisveris/eglence", "online alisveris").replace("ev tekstili", "zuccaciye")
        s = re.sub(r"akaryakit/otomotiv|otomotiv ve akaryakit", "otomotiv", s)
        s = MARKET_HARIC.sub(lambda m: m[0].replace("market", "mrkt"), s).replace("yapi mrkt", "yapi sektor")
        return [k for k, d in SEKTOR if re.search(d, s)]
    r = bul(baslik)
    if "sarj" in r:
        return r
    for k in bul(banka):
        if k not in r:
            r.append(k)
    return r or bul(oz)[:2] or ["diger"]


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


KAYNAK = [
    # anahtar, ad, liste, ayrıntıda metnin başladığı işaret(ler), bittiği işaretler
    ("bankkart", "Bankkart", "Ziraat Bankası", k_bankkart, ["Kampanya Koşulları"], ["<footer", "Benzer Kampanyalar", "Diğer Kampanyalar</"]),
    ("world", "VakıfBank World", "VakıfBank", k_vakif, ["<h1", "breadcrumb"], ["mainKampanyalarDesk", "<footer"]),
    ("wings", "Wings", "Akbank", k_wings, ["Kampanya Detayları"], ["<footer", "app-footer", "Diğer Kampanyalar"]),
    ("saglam", "Sağlam Kart", "Kuveyt Türk", k_saglam, ["<h1", "breadcrumb"], ["<footer"]),
    ("bonus", "Bonus", "Garanti BBVA", k_bonus, ["KATILMAK İÇİN", "<h1"], ["İLGİNİZİ ÇEKEBİLECEK", "<footer"]),
    ("maximum", "Maximum", "İş Bankası", k_maximum, ["<h1", "breadcrumb"], ["Geçmiş Kampanyalarımız", "<footer"]),
]


def govde_al(url, bas, son):
    h = al(url, dur="Geçmiş Kampanyalarımız") if "maximum.com.tr" in url else al(url)
    for b in bas:
        p = parca(h, b, son)
        if len(metin(p)) > 80:
            t = metin(p)
            m = re.search(r"KAMPANYA BAŞLANGIÇ VE BİTİŞ\s*([^\n]+)", t)     # Bonus: geçerlilik en altta ayrı satırda
            return m[1] + "\n" + t if m else t
    return ""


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
            print("  %-9s OKUNAMADI: %s (eski kayıt: %d)" % (k, str(e)[:120], len(kal)))
            return items, kaynak

        def isle(x):
            if x["bit"] and x["bit"] < bugun:
                return None
            o = ek.get((k, x["id"]))
            taze = o and o.get("g") and o["b"] == x["b"] and (dt.date.fromisoformat(bugun) - dt.date.fromisoformat(o["g"])).days < YENILE_GUN
            if taze:
                y = {a: o.get(a) for a in ("oz", "kat", "katM", "tavan", "g")}
                y["bas"], y["bit"] = o["bas"], o["bit"]
            else:
                try:
                    g = govde_al(x["u"], bas, son)
                    y = ayrinti(g, x["b"])
                    y["g"] = bugun if g else None
                    time.sleep(.2)
                except Exception:
                    y = {a: (o or {}).get(a) for a in ("oz", "kat", "katM", "tavan", "bas", "bit")}
                    y["g"] = None
            r = {"k": k, "id": x["id"], "b": kis(metin(html.unescape(x["b"])), 160), "u": x["u"],
                 "bas": x["bas"] or y["bas"], "bit": x["bit"] or y["bit"],
                 "ozel": ozel(x["b"]) or x.get("ozel", ""), "s": sektorler(x["b"], x["bs"], y["oz"] or ""), "tur": tur(x["b"]),
                 "oz": y["oz"] or "", "kat": y["kat"], "katM": y["katM"] or "", "tavan": y["tavan"] or "", "g": y["g"]}
            return None if r["bit"] and r["bit"] < bugun else r
        with ThreadPoolExecutor(4) as p:
            yeni = [x for x in p.map(isle, l) if x]
        items += yeni
        kaynak.append({"k": k, "ad": ad, "banka": banka, "ok": True, "n": len(yeni), "t": dt.datetime.now(TR).isoformat(timespec="minutes")})
        print("  %-9s liste %3d · güncel %3d · tarihli %3d · katılım bilgili %3d · üst sınırlı %3d · metni boş %d" % (
            k, len(l), len(yeni), sum(bool(x["bit"]) for x in yeni), sum(x["kat"] is not None for x in yeni),
            sum(bool(x["tavan"]) for x in yeni), sum(not x["oz"] for x in yeni)))
        return items, kaynak

    with ThreadPoolExecutor(len(KAYNAK)) as p:      # her kaynak ayrı site; aynı anda okunur
        s = list(p.map(bir, KAYNAK))
    items, kaynak = [x for a, _ in s for x in a], [x for _, b in s for x in b]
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
