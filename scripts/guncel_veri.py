#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pusulam · güncel makro veri üreticisi
=====================================

TCMB EVDS'den enflasyon (TÜFE), harcama kalemleri, mevduat faizleri ve TCMB
fonlama maliyetini çeker, hesaplar ve data/guncel.json dosyasına yazar.

Kullanım
  python scripts/guncel_veri.py              # EVDS'den çek, data/guncel.json'u güncelle (EVDS_KEY gerekir)
  python scripts/guncel_veri.py --dry-run    # anahtar olmadan, gömülü örnek veriyle hesapla; dosyaya yazmaz
  python scripts/guncel_veri.py --kontrol    # seri kodlarını EVDS'de dener, TÜFE veri grubunun seri listesini yazdırır; dosyaya yazmaz

Kurallar
  * API anahtarı yalnızca EVDS_KEY ortam değişkeninden okunur, HTTP başlığı "key" ile gönderilir
    (EVDS 2024'ten beri anahtarı adreste kabul etmiyor). Anahtar hiçbir yere yazdırılmaz.
  * Bir parça (ör. bir harcama kalemi) çekilemezse önceki JSON'daki değer korunur.
  * Program yalnızca hiçbir şey çekilemediyse hata koduyla (1) biter.
  * Veri değişmediyse dosya yeniden yazılmaz (gereksiz commit olmaz).
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import time
from pathlib import Path

# ============================================================================
#  AYAR BLOĞU  ·  seri kodları burada. Bir kod yanlışsa yalnızca o alan atlanır.
#  "durum": "dogrulandi" = birden fazla bağımsız kaynakta görüldü
#           "TODO"       = TÜİK/COICOP numaralandırmasından çıkarıldı, ilk çalıştırmada
#                          --kontrol çıktısıyla doğrulanmalı (yanlışsa ad deseniyle
#                          otomatik keşif denenir; o da olmazsa eski değer korunur)
# ============================================================================
BASE_URL = os.environ.get("EVDS_BASE", "https://evds3.tcmb.gov.tr/igmevdsms-dis").rstrip("/")

TUFE_GRUP = "bie_tukfiy2025"            # TÜFE (2025=100) veri grubu · dogrulandi
TUFE_GENEL = "TP.TUKFIY2025.GENEL"      # TÜFE genel endeks (2025=100, 2005'ten zincirlenmiş) · dogrulandi
CEKIRDEK_C = "TP.FE25.OKTG04"           # Özel kapsamlı TÜFE göstergesi C (çekirdek, 2025=100) · dogrulandi

# Harcama kalemleri. "k" anahtarları uygulamadaki (cfg.gv.kalem) anahtarlarla aynıdır.
# "adaylar" sırayla denenir; ilk veri veren kullanılır. "desen" EVDS seri adında aranır (keşif).
KALEMLER = [
    {"k": "market", "n": "Market", "durum": "dogrulandi",
     "adaylar": [("TP.TUKFIY2025.01", "Gıda ve alkolsüz içecekler")],
     "desen": r"^g[ıi]da ve alkols[üu]z i[çc]ecekler"},
    {"k": "kira", "n": "Kira", "durum": "dogrulandi",
     "adaylar": [("TP.FE25.OKTG24", "Gerçek kira")],
     "desen": None},
    {"k": "fatura", "n": "Fatura", "durum": "TODO",  # TODO: COICOP 04.5 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.045", "Elektrik, gaz ve diğer yakıtlar")],
     "desen": r"^elektrik,? gaz ve di[ğg]er yak[ıi]tlar"},
    {"k": "ulasim", "n": "Ulaşım", "durum": "TODO",  # TODO: COICOP 07 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.07", "Ulaştırma")],
     "desen": r"^ula[şs]t[ıi]rma$"},
    {"k": "yakit", "n": "Yakıt", "durum": "TODO",    # TODO: COICOP 07.2.2 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.0722", "Kişisel ulaşım araçları için yakıt")],
     "desen": r"(ki[şs]isel ula[şs][ıi]m ara[çc]lar[ıi].*yak[ıi]t|^yak[ıi]tlar ve ya[ğg]lar)"},
    {"k": "egitim", "n": "Eğitim", "durum": "TODO",  # TODO: COICOP 10 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.10", "Eğitim hizmetleri")],
     "desen": r"^e[ğg]itim( hizmetleri)?$"},
    {"k": "saglik", "n": "Sağlık", "durum": "TODO",  # TODO: COICOP 06 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.06", "Sağlık")],
     "desen": r"^sa[ğg]l[ıi]k$"},
    {"k": "abonelik", "n": "Abonelikler", "durum": "TODO",  # TODO: COICOP 08 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.08", "Bilgi ve iletişim")],
     "desen": r"^(bilgi ve ileti[şs]im|haberle[şs]me)$"},
    {"k": "lokanta", "n": "Lokanta", "durum": "TODO",  # TODO: COICOP 11 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.11", "Lokanta ve konaklama hizmetleri")],
     "desen": r"^lokanta(lar)? ve (konaklama|oteller)"},
    {"k": "giyim", "n": "Giyim", "durum": "TODO",    # TODO: COICOP 03 kodu doğrulanmalı
     "adaylar": [("TP.TUKFIY2025.03", "Giyim ve ayakkabı")],
     "desen": r"^giyim ve ayakkab[ıi]"},
]

# Mevduat faizleri: bankalarca açılan TL mevduata uygulanan ağırlıklı ortalama faiz (haftalık, akım)
MEVDUAT_3AY = "TP.TRY.MT02"   # 3 aya kadar vadeli · dogrulandi (TP.TRY.MT01 = 1 aya kadar)
MEVDUAT_1YIL = "TP.TRY.MT05"  # TODO: 1 yıl ve daha uzun vadeli olduğu MT01..MT06 sırasından çıkarıldı, doğrulanmalı
# TCMB: ağırlıklı ortalama fonlama maliyeti (AOFM) · dogrulandi · uygulamada "TCMB fonlama faizi"
TCMB_FONLAMA = "TP.APIFON4"

# --kontrol modunda seri listesi yazdırılacak veri grupları (yalnızca bilgi amaçlı)
KONTROL_GRUPLARI = [TUFE_GRUP, "bie_mt100h"]  # bie_mt100h: mevduat faizleri grubu olduğu tahmin ediliyor (TODO)

# Makul aralıklar (dışındaki değer reddedilir, eski değer korunur)
ARALIK_YUZDE = (-50.0, 300.0)
ARALIK_FAIZ = (0.0, 300.0)
ARALIK_FARK = (-50.0, 50.0)
# ============================================================================

KOK = Path(__file__).resolve().parent.parent
VARSAYILAN_CIKTI = KOK / "data" / "guncel.json"
TR_SAAT = dt.timezone(dt.timedelta(hours=3))  # Türkiye: UTC+3 (yaz saati yok)


class EvdsHata(Exception):
    pass


def log(msg):
    print(msg, flush=True)


# --------------------------------------------------------------------------- yardımcılar
def sayi(v):
    """EVDS değerini float'a çevirir; boş / ND / geçersiz ise None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        s = str(v).strip().replace(" ", "")
        if not s or s.upper() in ("ND", "NULL", "NAN", "-"):
            return None
        if "," in s and "." not in s:
            s = s.replace(",", ".")
        try:
            f = float(s)
        except ValueError:
            return None
    return f if math.isfinite(f) else None


def tarih_coz(t):
    """EVDS 'Tarih' alanı: aylık '2026-1' / '2026-01', günlük-haftalık '04-12-2026' ya da '2026-12-04'."""
    if not t:
        return None
    s = str(t).strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", s)
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), 1)
    m = re.fullmatch(r"(\d{1,2})[-./](\d{1,2})[-./](\d{4})", s)
    if m:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(\d{4})-Q([1-4])", s)
    if m:
        return dt.date(int(m.group(1)), 3 * int(m.group(2)) - 2, 1)
    return None


def items_coz(items, kod):
    """EVDS 'items' listesinden [(tarih, değer), ...] (tarihe göre sıralı) üretir."""
    kolon = kod.replace(".", "_")
    out = {}
    for it in items or []:
        if not isinstance(it, dict):
            continue
        v = it.get(kolon)
        if v is None:  # formül ekli kolon adları için (ör. TP_X_Y-1)
            for anahtar, deger in it.items():
                if anahtar.startswith(kolon):
                    v = deger
                    break
        v = sayi(v)
        d = tarih_coz(it.get("Tarih"))
        if v is not None and d is not None:
            out[d] = v
    return sorted(out.items())


def yuvarla(v, basamak=2):
    return None if v is None else round(v + 0.0, basamak)


def aralikta(v, aralik, ad):
    if v is None:
        return None
    if aralik[0] <= v <= aralik[1]:
        return v
    log(f"  ! {ad}: {v} makul aralığın ({aralik[0]}..{aralik[1]}) dışında, yok sayıldı")
    return None


def tr_kucuk(s):
    return str(s).replace("İ", "i").replace("I", "ı").lower().strip()


# --------------------------------------------------------------------------- EVDS istemcisi
class Evds:
    def __init__(self, key):
        import requests  # yalnızca gerçek modda gerekir
        self.key = key
        self.s = requests.Session()
        self.s.headers.update({"key": key, "User-Agent": "pusulam-veri/1.0", "Accept": "application/json"})
        self.basarili = 0
        self._gruplar = {}

    def _get(self, yol):
        url = f"{BASE_URL}/{yol}"
        son_hata = None
        for deneme in range(3):
            try:
                r = self.s.get(url, timeout=45)
            except Exception as e:  # ağ hatası
                son_hata = f"bağlantı hatası: {type(e).__name__}"
            else:
                if r.status_code == 200:
                    try:
                        return r.json()
                    except ValueError:
                        son_hata = "yanıt JSON değil (seri kodu ya da adres hatalı olabilir)"
                        break
                if r.status_code in (401, 403):
                    son_hata = f"HTTP {r.status_code} (anahtar geçersiz/yetkisiz ya da seri kodu erişilemez)"
                    break
                son_hata = f"HTTP {r.status_code}"
                if r.status_code < 500 and r.status_code != 429:
                    break
            time.sleep(2 * (deneme + 1))
        raise EvdsHata(son_hata or "bilinmeyen hata")

    def seri(self, kod, bas, bit):
        q = f"series={kod}&startDate={bas:%d-%m-%Y}&endDate={bit:%d-%m-%Y}&type=json"
        js = self._get(q)
        items = js.get("items") if isinstance(js, dict) else None
        veri = items_coz(items, kod)
        if veri:
            self.basarili += 1
        time.sleep(0.4)  # EVDS'ye nazik davran
        return veri

    def grup_listesi(self, grup):
        """[(kod, ad), ...] · serieList uç noktası."""
        if grup in self._gruplar:
            return self._gruplar[grup]
        js = self._get(f"serieList/type=json&code={grup}")
        if isinstance(js, dict):
            js = js.get("items") or js.get("series") or []
        out = []
        for it in js if isinstance(js, list) else []:
            if isinstance(it, dict) and it.get("SERIE_CODE"):
                out.append((str(it["SERIE_CODE"]), str(it.get("SERIE_NAME") or "")))
        self._gruplar[grup] = out
        return out


# --------------------------------------------------------------------------- hesaplar
def ay_kaydir(ym, k):
    t = ym[0] * 12 + (ym[1] - 1) + k
    return (t // 12, t % 12 + 1)


def endeks_hesapla(veri):
    """Aylık endeks serisinden TÜİK'in yayımladığı oranları hesaplar.

    aylik   : bu ay / geçen ay - 1
    onceki  : geçen ay / iki ay önce - 1
    yillik  : bu ay / geçen yılın aynı ayı - 1
    ytd     : bu ay / geçen yılın Aralık ayı - 1
    ort12   : TÜİK "12 aylık ortalamalara göre değişim" = son 12 ayın endeks ortalaması /
              önceki 12 ayın endeks ortalaması - 1  (kira artış üst sınırı, TBK md. 344)
    seri    : son 12 ayın aylık değişimleri (eskiden yeniye)
    """
    if not veri:
        return None
    m = {(d.year, d.month): v for d, v in veri}
    son = max(m)

    def deg(a, b):
        if a in m and b in m and m[b]:
            return (m[a] / m[b] - 1.0) * 100.0
        return None

    son12 = [m.get(ay_kaydir(son, -i)) for i in range(12)]
    onc12 = [m.get(ay_kaydir(son, -i)) for i in range(12, 24)]
    ort12 = None
    if all(x is not None for x in son12 + onc12):
        ort12 = (sum(son12) / sum(onc12) - 1.0) * 100.0

    # temel yılı karışmış seri koruması: aylık değişim %50'yi aşıyorsa veriye güvenme
    for i in range(24):
        d = deg(ay_kaydir(son, -i), ay_kaydir(son, -i - 1))
        if d is not None and abs(d) > 50:
            raise ValueError(f"{ay_kaydir(son, -i)} ayında %{d:.1f} sıçrama: seri tutarsız")

    return {
        "ay": f"{son[0]:04d}-{son[1]:02d}",
        "aylik": deg(son, ay_kaydir(son, -1)),
        "onceki": deg(ay_kaydir(son, -1), ay_kaydir(son, -2)),
        "yillik": deg(son, ay_kaydir(son, -12)),
        "ytd": deg(son, (son[0] - 1, 12)),
        "ort12": ort12,
        "seri": [deg(ay_kaydir(son, -i), ay_kaydir(son, -i - 1)) for i in range(11, -1, -1)],
    }


def son_ve_fark(veri, gun=28):
    """Günlük/haftalık seri: (son tarih, son değer, ~4 hafta önceki değer)."""
    if not veri:
        return None, None, None
    d, v = veri[-1]
    esik = d - dt.timedelta(days=gun)
    onceki = [x for x in veri if x[0] <= esik]
    return d, v, (onceki[-1][1] if onceki else None)


# --------------------------------------------------------------------------- veri toplama
def denenmis_seri(evds, kod, bas, bit, ad):
    try:
        veri = evds.seri(kod, bas, bit)
    except EvdsHata as e:
        log(f"  ! {ad} ({kod}): {e}")
        return None
    if not veri:
        log(f"  ! {ad} ({kod}): veri gelmedi (kod yanlış ya da arşivlenmiş olabilir)")
        return None
    log(f"  ✓ {ad} ({kod}): {len(veri)} gözlem, son {veri[-1][0]} = {veri[-1][1]}")
    return veri


def kesfet(evds, desen):
    """TÜFE veri grubunda ad deseniyle seri arar; en kısa adlı eşleşmeyi döndürür."""
    if not desen:
        return None
    try:
        liste = evds.grup_listesi(TUFE_GRUP)
    except EvdsHata as e:
        log(f"  ! seri listesi alınamadı ({TUFE_GRUP}): {e}")
        return None
    rx = re.compile(desen)
    adaylar = []
    for kod, ad in liste:
        temiz = re.sub(r"^\s*[\d.]+\s*[-.)]?\s*", "", tr_kucuk(ad))   # baştaki "07.2.2 " gibi numaraları at
        temiz = re.sub(r"\s*\(.*?\)\s*", " ", temiz).strip()          # "(2025=100)" gibi ekleri at
        if rx.search(temiz):
            adaylar.append((len(temiz), kod, ad))
    if not adaylar:
        return None
    adaylar.sort()
    return adaylar[0][1], adaylar[0][2]


def topla(evds, bugun):
    """EVDS'den her şeyi çeker. Dönüş: (yeni_parcalar, kaynak_notlari)."""
    yeni = {"enf": None, "cekirdek": None, "kalem": {}, "faiz": {}}
    kaynak = {"tufe": TUFE_GENEL, "cekirdek": CEKIRDEK_C, "kalem": {}, "faiz": {}}
    bas_aylik = dt.date(bugun.year - 3, 1, 1)

    log("TÜFE genel endeks")
    veri = denenmis_seri(evds, TUFE_GENEL, bas_aylik, bugun, "TÜFE genel")
    if veri:
        try:
            yeni["enf"] = endeks_hesapla(veri)
        except ValueError as e:
            log(f"  ! TÜFE genel: {e}")

    log("Çekirdek enflasyon (C)")
    veri = denenmis_seri(evds, CEKIRDEK_C, bas_aylik, bugun, "Çekirdek C")
    if veri:
        try:
            h = endeks_hesapla(veri)
            yeni["cekirdek"] = (h["ay"], h["yillik"])
        except ValueError as e:
            log(f"  ! Çekirdek C: {e}")

    log("Harcama kalemleri")
    for q in KALEMLER:
        bulunan = None
        denenen = set()
        for kod, s in q["adaylar"]:
            denenen.add(kod)
            veri = denenmis_seri(evds, kod, bas_aylik, bugun, q["n"])
            if veri:
                bulunan = (kod, s, veri)
                break
        if not bulunan and q.get("desen"):
            k = kesfet(evds, q["desen"])
            if k and k[0] not in denenen:
                log(f"  → {q['n']}: seri listesinde bulundu: {k[0]} ({k[1]}). Ayar bloğunu bu kodla güncelleyin.")
                veri = denenmis_seri(evds, k[0], bas_aylik, bugun, q["n"])
                if veri:
                    bulunan = (k[0], q["adaylar"][0][1], veri)
        if not bulunan:
            continue
        try:
            h = endeks_hesapla(bulunan[2])
        except ValueError as e:
            log(f"  ! {q['n']}: {e}")
            continue
        yeni["kalem"][q["k"]] = {"s": bulunan[1], "y": h["yillik"], "a": h["aylik"], "ay": h["ay"]}
        kaynak["kalem"][q["k"]] = bulunan[0]

    log("Faizler")
    bas_gunluk = bugun - dt.timedelta(days=120)
    for alan, kod, ad in (("m3", MEVDUAT_3AY, "Mevduat 3 aya kadar"),
                          ("y1", MEVDUAT_1YIL, "Mevduat 1 yıl ve üzeri")):
        veri = denenmis_seri(evds, kod, bas_gunluk, bugun, ad)
        if veri:
            d, v, _ = son_ve_fark(veri)
            yeni["faiz"][alan] = (d, v)
            kaynak["faiz"][alan] = kod
    veri = denenmis_seri(evds, TCMB_FONLAMA, bas_gunluk, bugun, "TCMB fonlama (AOFM)")
    if veri:
        d, v, onceki = son_ve_fark(veri)
        yeni["faiz"]["tcmb"] = (d, v)
        yeni["faiz"]["tcmbD"] = (d, None if onceki is None else v - onceki)
        kaynak["faiz"]["tcmb"] = TCMB_FONLAMA
    return yeni, kaynak


# --------------------------------------------------------------------------- birleştirme
def birlestir(eski, yeni, kaynak):
    """Yeni değerleri eski JSON'un üstüne yazar; gelmeyen/aralık dışı parçalar eski haliyle kalır."""
    out = json.loads(json.dumps(eski)) if isinstance(eski, dict) else {}
    out["v"] = 1
    out["source"] = "TCMB EVDS"
    enf = out.get("enf") if isinstance(out.get("enf"), dict) else {}
    degisti_parca = []

    e = yeni.get("enf")
    if e:
        eski_ay = enf.get("ay") or ""
        if eski_ay and e["ay"] < eski_ay:
            log(f"  ! TÜFE: gelen ay ({e['ay']}) kayıtlıdan ({eski_ay}) eski, yok sayıldı")
        else:
            enf["ay"] = e["ay"]
            for k in ("aylik", "onceki", "yillik", "ytd", "ort12"):
                v = aralikta(e[k], ARALIK_YUZDE, f"enf.{k}")
                if v is not None:
                    enf[k] = yuvarla(v)
            seri = [aralikta(x, ARALIK_YUZDE, "enf.seri") for x in e["seri"]]
            if all(x is not None for x in seri):
                enf["seri"] = [yuvarla(x) for x in seri]
            degisti_parca.append("enf")
    c = yeni.get("cekirdek")
    if c:
        v = aralikta(c[1], ARALIK_YUZDE, "enf.cekirdek")
        if v is not None:
            enf["cekirdek"] = yuvarla(v)
            degisti_parca.append("cekirdek")
    out["enf"] = enf

    # kalemler: eski listedeki sıra/adlar korunur, yeni gelenler güncellenir, eskide olmayanlar eklenir
    eski_kalem = {q.get("k"): q for q in (out.get("kalem") or []) if isinstance(q, dict)}
    ayarlar = {q["k"]: q for q in KALEMLER}
    sira = [q["k"] for q in KALEMLER] + [k for k in eski_kalem if k not in ayarlar]
    liste = []
    for k in sira:
        q = dict(eski_kalem.get(k) or {})
        g = yeni["kalem"].get(k)
        if g:
            y = aralikta(g["y"], ARALIK_YUZDE, f"kalem.{k}.y")
            a = aralikta(g["a"], ARALIK_YUZDE, f"kalem.{k}.a")
            if y is not None and a is not None:
                q.update({"k": k, "n": q.get("n") or ayarlar[k]["n"], "s": g["s"], "y": yuvarla(y), "a": yuvarla(a)})
                degisti_parca.append(f"kalem.{k}")
        if q.get("k") and q.get("n") and q.get("y") is not None:
            liste.append({"k": q["k"], "n": q["n"], "s": q.get("s", ""), "y": q["y"], "a": q.get("a")})
    liste.sort(key=lambda q: -(q["y"] if q["y"] is not None else -999))
    out["kalem"] = liste[:16]

    faiz = out.get("faiz") if isinstance(out.get("faiz"), dict) else {}
    tarih = None
    for alan, aralik in (("m3", ARALIK_FAIZ), ("y1", ARALIK_FAIZ), ("tcmb", ARALIK_FAIZ), ("tcmbD", ARALIK_FARK)):
        g = yeni["faiz"].get(alan)
        if not g:
            continue
        v = aralikta(g[1], aralik, f"faiz.{alan}")
        if v is not None:
            faiz[alan] = yuvarla(v)
            degisti_parca.append(f"faiz.{alan}")
            if alan in ("m3", "y1") and (tarih is None or g[0] > tarih):
                tarih = g[0]
    if tarih is None and yeni["faiz"].get("tcmb"):
        tarih = yeni["faiz"]["tcmb"][0]
    if tarih:
        faiz["tarih"] = tarih.isoformat()
    out["faiz"] = faiz

    out["seriler"] = {
        "tufe": kaynak.get("tufe"), "cekirdek": kaynak.get("cekirdek"),
        "kalem": {**(out.get("seriler") or {}).get("kalem", {}), **kaynak.get("kalem", {})},
        "faiz": {**(out.get("seriler") or {}).get("faiz", {}), **kaynak.get("faiz", {})},
        "ort12": "TÜİK 12 aylık ortalamalara göre değişim: son 12 ay endeks ortalaması / önceki 12 ay ortalaması - 1",
    }
    return out, degisti_parca


def veri_kismi(d):
    """Karşılaştırma için zaman damgaları hariç içerik."""
    return {k: v for k, v in (d or {}).items() if k not in ("updated", "upd")}


def yaz(yol, veri):
    yol.parent.mkdir(parents=True, exist_ok=True)
    metin = json.dumps(veri, ensure_ascii=False, indent=1) + "\n"
    yol.write_text(metin, encoding="utf-8", newline="\n")


def sirala(d):
    sira = ["v", "updated", "upd", "source", "enf", "kalem", "faiz", "seriler"]
    return {**{k: d[k] for k in sira if k in d}, **{k: v for k, v in d.items() if k not in sira}}


# --------------------------------------------------------------------------- örnek (dry-run) veri
# 2024-01 … 2026-11 aylık TÜFE değişimleri (%): 2024-2025 gerçek TÜİK değerleri, Ara 2025-Kas 2026
# kullanıcının elle girdiği seri. Endeks bundan üretilir ve EVDS yanıt biçiminde paketlenir.
ORNEK_AYLIK = [6.70, 4.53, 3.16, 3.18, 3.37, 1.64, 3.23, 2.47, 2.97, 2.88, 2.24, 1.03,
               5.03, 2.27, 2.46, 3.00, 1.53, 1.37, 2.06, 2.04, 3.23, 2.55, 0.87, 0.9,
               4.8, 3.0, 1.9, 4.2, 1.7, 1.0, 1.8, 1.8, 1.8, 2.6, 1.1]


def ornek_endeks(aylik, bas=(2023, 12), taban=100.0, kod="TP.X"):
    kol = kod.replace(".", "_")
    items, v, ym = [], taban, bas
    items.append({"Tarih": f"{ym[0]}-{ym[1]}", kol: f"{v:.2f}", "UNIXTIME": {"$numberLong": "0"}})
    for a in aylik:
        v *= 1 + a / 100.0
        ym = ay_kaydir(ym, 1)
        items.append({"Tarih": f"{ym[0]}-{ym[1]}", kol: f"{v:.2f}", "UNIXTIME": {"$numberLong": "0"}})
    return items


def ornek_gunluk(kod, son, degerler, adim=7):
    kol = kod.replace(".", "_")
    items = []
    for i, v in enumerate(reversed(degerler)):
        d = son - dt.timedelta(days=i * adim)
        items.append({"Tarih": d.strftime("%d-%m-%Y"), kol: None if v is None else str(v)})
    return list(reversed(items))


class OrnekEvds:
    """EVDS yerine geçen sahte istemci: gerçek yanıt biçiminde (items/Tarih/TP_...) veri döndürür."""

    def __init__(self):
        self.basarili = 0
        son = dt.date(2026, 12, 4)
        olcek = lambda k: [round(a * k, 3) for a in ORNEK_AYLIK]
        self.veri = {
            TUFE_GENEL: ornek_endeks(ORNEK_AYLIK, kod=TUFE_GENEL),
            CEKIRDEK_C: ornek_endeks(olcek(0.93), kod=CEKIRDEK_C),
            "TP.TUKFIY2025.01": ornek_endeks(olcek(1.05), kod="TP.TUKFIY2025.01"),
            "TP.FE25.OKTG24": ornek_endeks(olcek(1.25), kod="TP.FE25.OKTG24"),
            "TP.TUKFIY2025.07": ornek_endeks(olcek(1.4), kod="TP.TUKFIY2025.07"),
            # yakıt: ayardaki kod bilerek yok -> ad deseniyle keşif yolu sınanır
            "TP.TUKFIY2025.0721": ornek_endeks(olcek(1.7), kod="TP.TUKFIY2025.0721"),
            MEVDUAT_3AY: ornek_gunluk(MEVDUAT_3AY, son, [45.1, 44.6, 44.2, None, 43.78]),
            MEVDUAT_1YIL: ornek_gunluk(MEVDUAT_1YIL, son, [34.0, 33.8, 33.5, 33.4, 33.26]),
            TCMB_FONLAMA: ornek_gunluk(TCMB_FONLAMA, son, [36.0] * 4 + [39.0] * 4, adim=7),
        }
        self.liste = [("TP.TUKFIY2025.GENEL", "Genel"), ("TP.TUKFIY2025.01", "01. Gıda ve alkolsüz içecekler"),
                      ("TP.TUKFIY2025.07", "07. Ulaştırma"),
                      ("TP.TUKFIY2025.0721", "07.2.2 Kişisel ulaşım araçları için yakıtlar ve yağlar (2025=100)")]

    def seri(self, kod, bas, bit):
        if kod not in self.veri:
            raise EvdsHata("HTTP 400")
        v = [x for x in items_coz(self.veri[kod], kod) if bas <= x[0] <= bit]
        if v:
            self.basarili += 1
        return v

    def grup_listesi(self, grup):
        return self.liste if grup == TUFE_GRUP else []


def oz_sinama():
    """Hesap fonksiyonlarının elle doğrulanabilir küçük sınamaları."""
    # her ay %1 artan endeks: aylık 1, yıllık 1.01^12-1 = 12.6825, ort12 de 12.6825
    veri = [(dt.date(2024 + (i // 12), i % 12 + 1, 1), 100 * 1.01 ** i) for i in range(30)]
    h = endeks_hesapla(veri)
    assert h["ay"] == "2026-06", h["ay"]
    assert abs(h["aylik"] - 1.0) < 1e-9 and abs(h["onceki"] - 1.0) < 1e-9
    assert abs(h["yillik"] - 12.682503) < 1e-5, h["yillik"]
    assert abs(h["ort12"] - 12.682503) < 1e-5, h["ort12"]
    assert abs(h["ytd"] - (1.01 ** 6 - 1) * 100) < 1e-9          # Haziran / Aralık
    assert len(h["seri"]) == 12 and all(abs(x - 1) < 1e-9 for x in h["seri"])
    # ort12 tanımı: ortalamaların oranı (TÜİK), yıllık oranların ortalaması değil
    # önceki 12 ay 100, son 12 ay 110 -> ort12 tam %10 (yıllık oranların ortalaması 10/12 olurdu)
    veri2 = [(dt.date(2024 + (i // 12), i % 12 + 1, 1), 100.0 if i < 12 else 110.0) for i in range(24)]
    assert abs(endeks_hesapla(veri2)["ort12"] - 10.0) < 1e-9
    assert tarih_coz("2026-1") == dt.date(2026, 1, 1) and tarih_coz("04-12-2026") == dt.date(2026, 12, 4)
    assert sayi("ND") is None and sayi("43,78") == 43.78 and sayi("") is None
    d, v, o = son_ve_fark([(dt.date(2026, 11, 1), 36.0), (dt.date(2026, 11, 20), 37.0), (dt.date(2026, 12, 4), 39.0)])
    assert (v, o) == (39.0, 36.0)
    try:
        endeks_hesapla([(dt.date(2025, 12, 1), 100.0), (dt.date(2026, 1, 1), 3.0)])
        raise AssertionError("sıçrama yakalanmadı")
    except ValueError:
        pass
    log("Öz sınamalar: tamam (8/8)")


# --------------------------------------------------------------------------- ana akış
def kontrol(evds, bugun, ek_gruplar):
    for grup in KONTROL_GRUPLARI + list(ek_gruplar or []):
        log(f"\n=== Veri grubu: {grup} ===")
        try:
            liste = evds.grup_listesi(grup)
        except EvdsHata as e:
            log(f"  ! alınamadı: {e}")
            continue
        if not liste:
            log("  (boş ya da grup kodu yanlış)")
        for kod, ad in liste:
            log(f"  {kod:<28} {ad}")
    log("\n=== Ayar bloğundaki kodlar ===")
    bas = dt.date(bugun.year - 1, 1, 1)
    kodlar = [(TUFE_GENEL, "TÜFE genel"), (CEKIRDEK_C, "Çekirdek C"), (MEVDUAT_3AY, "Mevduat 3 ay"),
              (MEVDUAT_1YIL, "Mevduat 1 yıl+"), (TCMB_FONLAMA, "TCMB fonlama")]
    kodlar += [(kod, f"{q['n']} · {s} [{q['durum']}]") for q in KALEMLER for kod, s in q["adaylar"]]
    for kod, ad in kodlar:
        denenmis_seri(evds, kod, bas, bugun, ad)


def main(argv=None):
    p = argparse.ArgumentParser(description="TCMB EVDS'den Pusulam güncel verilerini üretir.")
    p.add_argument("--dry-run", "--ornek", dest="dry", action="store_true",
                   help="anahtarsız, gömülü örnek veriyle çalış; dosyaya yazma")
    p.add_argument("--kontrol", action="store_true", help="seri kodlarını dene ve listele; dosyaya yazma")
    p.add_argument("--grup", action="append", default=[], help="--kontrol ile listelenecek ek veri grubu kodu")
    p.add_argument("--cikti", default=str(VARSAYILAN_CIKTI), help="JSON dosyası (varsayılan data/guncel.json)")
    a = p.parse_args(argv)

    simdi = dt.datetime.now(dt.timezone.utc)
    bugun = simdi.astimezone(TR_SAAT).date()
    cikti = Path(a.cikti)

    if a.dry:
        oz_sinama()
        evds = OrnekEvds()
        bugun = dt.date(2026, 12, 17)
    else:
        key = (os.environ.get("EVDS_KEY") or "").strip()
        if not key:
            log("HATA: EVDS_KEY tanımlı değil. GitHub'da Settings › Secrets and variables › Actions › "
                "New repository secret ile EVDS_KEY adında ekleyin.")
            return 1
        evds = Evds(key)

    if a.kontrol:
        try:
            kontrol(evds, bugun, a.grup)
        except EvdsHata as e:
            log(f"HATA: {e}")
            return 1
        return 0

    try:
        eski = json.loads(cikti.read_text(encoding="utf-8")) if cikti.exists() else {}
    except (OSError, ValueError) as e:
        log(f"  ! önceki JSON okunamadı ({e}); sıfırdan oluşturulacak")
        eski = {}

    try:
        yeni, kaynak = topla(evds, bugun)
    except EvdsHata as e:
        log(f"HATA: {e}")
        return 1

    if evds.basarili == 0:
        log("HATA: EVDS'den hiçbir seri çekilemedi; dosya değiştirilmedi.\n"
            "  Olası nedenler: EVDS_KEY yanlış kopyalandı (başında/sonunda boşluk olmamalı), EVDS geçici olarak "
            "kapalı ya da adres değişti (EVDS_BASE).")
        return 1

    sonuc, parcalar = birlestir(eski, yeni, kaynak)
    log(f"\nGüncellenen parçalar ({len(parcalar)}): {', '.join(parcalar) or '-'}")

    if a.dry:
        sonuc["updated"] = simdi.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        sonuc["upd"] = bugun.isoformat()
        log("\n--- dry-run çıktısı (dosyaya yazılmadı) ---")
        log(json.dumps(sirala(sonuc), ensure_ascii=False, indent=1))
        return 0

    if veri_kismi(sonuc) == veri_kismi(eski):
        log("Veri değişmedi; dosya yazılmadı.")
        return 0
    sonuc["updated"] = simdi.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    sonuc["upd"] = bugun.isoformat()
    yaz(cikti, sirala(sonuc))
    log(f"Yazıldı: {cikti}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
