"""Ay başı sorgusu bugün çalışsın mı: ayın 1'i ve ayın ilk iş günü.

Kullanım: ZAMAN="<tetikleyen cron>" python scripts/ay_basi.py   →  calis=evet | calis=hayir
Ay başı satırından (AY_BASI) gelmeyen her koşu çalışır: günlük saatler ve elle başlatma.
"""
import datetime as dt
import os

AY_BASI = "10 2,8,11,15 1-4 * *"  # kampanya.yml'deki satırla aynı olmalı
TR = dt.timezone(dt.timedelta(hours=3))
# İlk iş gününü yalnız 1 Ocak ve 1 Mayıs öteleyebilir; öbür sabit tatiller ayın başında değil.
# Bayram ayın ilk günlerine denk gelirse tarihleri buraya ekle: "YYYY-AA-GG".
TATIL = {(1, 1), (5, 1)}
BAYRAM = set()


def ilk_is_gunu(y, a):
    g = dt.date(y, a, 1)
    while g.weekday() > 4 or (g.month, g.day) in TATIL or g.isoformat() in BAYRAM:
        g += dt.timedelta(days=1)
    return g


def calis(zaman, bugun):
    return zaman != AY_BASI or bugun.day == 1 or bugun == ilk_is_gunu(bugun.year, bugun.month)


if __name__ == "__main__":
    print("calis=" + ("evet" if calis(os.environ.get("ZAMAN", ""), dt.datetime.now(TR).date()) else "hayir"))
