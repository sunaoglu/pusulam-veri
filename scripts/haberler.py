#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pusulam · ekonomi haberleri toplayıcı
=====================================

Türkçe ekonomi kaynaklarının RSS akışlarını okur; her haber için yalnızca başlık, kaynağın kendi
kısa özeti (en çok 220 karakter), kaynak adı, saat ve bağlantıyı alır; kategori (Türkiye / Dünya /
Piyasalar), "Önemli" etiketi ve bütçe kalemi bağlantısı ekler ve data/haberler.json dosyasına yazar.
Haberin tam metni kopyalanmaz; uygulamada habere dokununca kaynağın sitesi açılır.

Kullanım
  python scripts/haberler.py            # akışları oku, data/haberler.json'u yaz
  python scripts/haberler.py --dene     # dosyaya yazmadan özet çıktısı ver

Yalnızca Python standart kitaplığı kullanılır (ek paket gerekmez).
"""
import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

KAYNAKLAR = [
    # ad, adres, varsayılan kategori (None = başlıktan tahmin), yalnızca ekonomi süzgeci gerekli mi
    ("Bloomberg HT", "https://www.bloomberght.com/rss", None, False),
    ("CNBC-e", "https://www.cnbce.com/rss", None, True),
    ("Investing", "https://tr.investing.com/rss/news_14.rss", "piyasa", False),
    ("Investing", "https://tr.investing.com/rss/news.rss", "piyasa", False),
    ("AA", "https://www.aa.com.tr/tr/rss/default?cat=ekonomi", "turkiye", False),
    ("Dünya", "https://www.dunya.com/rss", None, True),
    ("Ekonomim", "https://www.ekonomim.com/export/rss", None, True),
]

SAAT_SINIRI = 36          # bu kadar saatten eski haberler alınmaz
EN_FAZLA = 80             # dosyada tutulacak en fazla haber
KAYNAK_BASINA = 25        # bir kaynaktan en fazla
OZET_UZUNLUK = 220

KOK = Path(__file__).resolve().parent.parent
CIKTI = KOK / "data" / "haberler.json"


def kucuk(s):
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


# ---- sınıflandırma kuralları (küçük harfe çevrilmiş metinde aranır) ----
EKONOMI = re.compile(
    r"ekonomi|enflasyon|faiz|merkez bankas|tcmb|fed\b|ecb|borsa|bist|hisse|piyasa|dolar|euro|avro|kur\b|kurlar|"
    r"altın|gümüş|petrol|brent|akaryakıt|benzin|motorin|doğalgaz|elektrik|zam|vergi|bütçe|ihracat|ithalat|"
    r"büyüme|gsyh|işsizlik|maaş|ücret|asgari|emekli|kredi|mevduat|banka|tahvil|eurobond|cds|yatırım|şirket|"
    r"sanayi|üretim|ticaret|fiyat|kira|konut|otomotiv|tüik|imf|dünya bankası|ekonomik|finans|kripto|bitcoin")
# Not: Türkçede kısa kökler başka kelimelerin içinde geçer ("için" ⊃ "çin", "altıncı" ⊃ "altın"),
# bu yüzden kısa sözcükler \b sınırıyla aranır.
DUNYA = re.compile(
    r"\babd\b|\bamerika|\bfed\b|\bavrupa|\bab\b|\becb\b|\bçin(?:'|’|\b)|\bjaponya|\balmanya|\bingiltere|\brusya|\bukrayna|"
    r"wall street|\bnasdaq|s&p|dow jones|\btrump|\bimf\b|\bopec\b|\bküresel|dünya bankası|\basya\b|\basya'|petrol fiyat|\bbrent")
PIYASA = re.compile(
    r"\bborsa|\bbist\b|\bhisse|\bendeks|dolar/tl|\bdolar|\beuro\b|\bavro|\bkur\b|\bkurlar|\baltın(?!c)|\bgümüş|\bons\b|"
    r"\bpetrol|\bbrent|\btahvil|\beurobond|\bcds\b|\bkripto|\bbitcoin|\bpiyasalar|\bnasdaq|wall street|s&p|dow jones|\bemtia")
ONEMLI = re.compile(
    r"faiz karar|ppk|para politikası kurulu|politika faizi|enflasyon (rakam|verisi|açıklan)|tüfe|tüik.*enflasyon|"
    r"enflasyon.*(yüzde|%)|asgari ücret|memur maaş|emekli (maaş|zam)|akaryakıt(a)? zam|benzin(e)? zam|motorin(e)? zam|"
    r"elektrik(e)? zam|doğalgaz(a)? zam|kira artış|vergi düzenleme|merkez bankası.*(karar|faiz)|fed.*faiz")
KALEMLER = [
    ("yakit", re.compile(r"\bakaryakıt|\bbenzin|\bmotorin|\blpg\b|\botogaz|pompa fiyat")),
    ("kira", re.compile(r"\bkira(?:sı|lar|ları|da|ya|yı|nın|cı|cılar|cıların)?\b|kira artış|konut fiyat|\bev fiyat")),
    ("fatura", re.compile(r"\belektrik (?:fiyat|zam|tarife|fatura)|\bdoğal ?gaz (?:fiyat|zam|tarife|fatura)|\bfatura")),
    ("market", re.compile(r"gıda fiyat|gıda enflasyon|\bekmek|\bmarket|süt fiyat|\bet fiyat|\bsebze|\bmeyve")),
    ("ulasim", re.compile(r"toplu taşıma|ulaşım ücret|köprü ve otoyol|otoyol ücret|bilet fiyat")),
    ("maas", re.compile(r"asgari ücret|memur maaş|emekli maaş|maaş zam|ücret artış")),
    ("faiz", re.compile(r"\bmevduat|politika faizi|faiz karar|kredi faiz")),
    ("altin", re.compile(r"\baltın(?!c)|\bons\b")),
    ("doviz", re.compile(r"\bdolar|\beuro\b|\bavro|\bdöviz|\bkur\b")),
]


def temizle(s):
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def kisalt(s, n):
    if len(s) <= n:
        return s
    kes = s[: n - 1]
    bosluk = kes.rfind(" ")
    if bosluk > n * 0.6:
        kes = kes[:bosluk]
    return kes.rstrip(" ,;:-") + "…"


def tarih_coz(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError):
        d = None
    if d is None:
        for bicim in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
            try:
                d = dt.datetime.strptime(s, bicim)
                break
            except ValueError:
                continue
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone(dt.timedelta(hours=3)))
    return d.astimezone(dt.timezone.utc)


def getir(url):
    istek = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; pusulam-haber/1.0; +https://github.com/)",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    })
    with urllib.request.urlopen(istek, timeout=25) as y:
        return y.read()


def akis_oku(ad, url, varsayilan_kat, suz):
    veri = getir(url)
    kok = ET.fromstring(veri)
    out = []
    for it in kok.iter("item"):
        def al(etiket):
            e = it.find(etiket)
            return e.text if e is not None and e.text else ""
        baslik = temizle(al("title"))
        link = (al("link") or "").strip()
        if not baslik or not link.startswith("http"):
            continue
        ozet = temizle(al("description"))
        if ozet.lower().startswith(baslik.lower()[:40].lower()):
            ozet = ozet[len(baslik):].strip(" .-–:") if len(ozet) > len(baslik) + 20 else ""
        tarih = tarih_coz(al("pubDate") or al("{http://purl.org/dc/elements/1.1/}date"))
        metin = kucuk(baslik + " " + ozet)
        if suz and not EKONOMI.search(metin):
            continue
        out.append({"baslik": baslik, "ozet": kisalt(ozet, OZET_UZUNLUK), "kaynak": ad, "link": link,
                    "tarih": tarih, "_metin": metin, "_kat": varsayilan_kat})
        if len(out) >= KAYNAK_BASINA:
            break
    return out


def kategori(h):
    m = h["_metin"]
    if PIYASA.search(kucuk(h["baslik"])) or h["_kat"] == "piyasa":
        if DUNYA.search(m) and not re.search(r"bist|borsa istanbul|dolar/tl|gram altın", m):
            return "dunya"
        return "piyasa"
    if DUNYA.search(m):
        return "dunya"
    return h["_kat"] or "turkiye"


def benzer_anahtar(baslik):
    k = re.sub(r"[^a-zçğıöşü0-9 ]", " ", kucuk(baslik))
    kelimeler = [w for w in k.split() if len(w) > 3][:7]
    return " ".join(sorted(kelimeler))


def topla():
    simdi = dt.datetime.now(dt.timezone.utc)
    sinir = simdi - dt.timedelta(hours=SAAT_SINIRI)
    hepsi, kaynak_durum = [], {}
    for ad, url, kat, suz in KAYNAKLAR:
        try:
            liste = akis_oku(ad, url, kat, suz)
            kaynak_durum[url] = len(liste)
            print(f"  ✓ {ad:<13} {len(liste):>3} haber  ({url})", flush=True)
            hepsi.extend(liste)
        except Exception as e:  # bir kaynak bozuksa diğerleri devam eder
            kaynak_durum[url] = f"hata: {type(e).__name__}"
            print(f"  ! {ad:<13} alınamadı: {type(e).__name__}: {str(e)[:120]}", flush=True)
        time.sleep(0.5)

    gorulen_link, gorulen_baslik, sonuc = set(), set(), []
    hepsi.sort(key=lambda h: h["tarih"] or sinir, reverse=True)
    for h in hepsi:
        if h["tarih"] and h["tarih"] < sinir:
            continue
        if h["tarih"] and h["tarih"] > simdi + dt.timedelta(minutes=30):
            h["tarih"] = simdi
        anahtar = benzer_anahtar(h["baslik"])
        if h["link"] in gorulen_link or anahtar in gorulen_baslik:
            continue
        gorulen_link.add(h["link"])
        gorulen_baslik.add(anahtar)
        m = h["_metin"]
        kalemler = [k for k, rx in KALEMLER if rx.search(m)][:2]
        sonuc.append({
            "id": hashlib.sha1(h["link"].encode("utf-8")).hexdigest()[:12],
            "baslik": h["baslik"],
            "ozet": h["ozet"],
            "kaynak": h["kaynak"],
            "link": h["link"],
            "tarih": (h["tarih"] or simdi).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "kat": kategori(h),
            "onemli": bool(ONEMLI.search(m)),
            "kalem": kalemler,
        })
        if len(sonuc) >= EN_FAZLA:
            break
    return {
        "v": 1,
        "guncellendi": simdi.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "kaynaklar": sorted({k[0] for k in KAYNAKLAR}),
        "haberler": sonuc,
    }, kaynak_durum


def main(argv=None):
    p = argparse.ArgumentParser(description="Pusulam ekonomi haberleri toplayıcı")
    p.add_argument("--dene", action="store_true", help="dosyaya yazmadan özet ver")
    p.add_argument("--cikti", default=str(CIKTI))
    a = p.parse_args(argv)
    veri, durum = topla()
    n = len(veri["haberler"])
    if n == 0:
        print("HATA: hiçbir kaynaktan haber alınamadı; dosya değiştirilmedi.")
        return 1
    sayac = {}
    for h in veri["haberler"]:
        sayac[h["kat"]] = sayac.get(h["kat"], 0) + 1
    print(f"\nToplam {n} haber · " + ", ".join(f"{k}: {v}" for k, v in sorted(sayac.items())) +
          f" · önemli: {sum(1 for h in veri['haberler'] if h['onemli'])}")
    if a.dene:
        for h in veri["haberler"][:12]:
            print(f"  [{h['kat']:<7}]{'[!]' if h['onemli'] else '   '} {h['kaynak']:<12} {h['baslik'][:80]}  {h['kalem']}")
        return 0
    yol = Path(a.cikti)
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"Yazıldı: {yol}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
