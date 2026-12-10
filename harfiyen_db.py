"""
Harfiyen'in Python betikleri (bilirim.py, soru_ajani.py, havuz_esitle.py) için ortak Supabase bağlantısı.

Bağlantı adresi şu sırayla aranır:
  1. HARFIYEN_DATABASE_URL ortam değişkeni
  2. Depo kökündeki .env dosyasında HARFIYEN_DATABASE_URL=... satırı

Adres Supabase panelinde: Connect > Session pooler (IPv4 için) bağlantı dizesi.
Gereken paket:  pip install "psycopg[binary]"

Tablolar (supabase/migrations içinde tanımlı):
  harfiyen_sorular            oyunun soru havuzu (durum: aday | onaylandi | reddedildi)
  harfiyen_bilirim_videolar   Ben Bilirim videoları
  harfiyen_bilirim_sorular    Ben Bilirim'den çıkarılan ham sorular
"""
import os
import sys

KOK = os.path.dirname(os.path.abspath(__file__))

SORULAR = "harfiyen_sorular"
BILIRIM_VIDEOLAR = "harfiyen_bilirim_videolar"
BILIRIM_SORULAR = "harfiyen_bilirim_sorular"

HAVUZ_ALANLARI = ["kategori", "tanim", "cevap", "harf_deseni", "harf_sayisi",
                  "zorluk", "puan", "durum", "tur", "kaynak", "guven"]


def _env_dosyasindan(anahtar):
    yol = os.path.join(KOK, ".env")
    if not os.path.exists(yol):
        return None
    with open(yol, encoding="utf-8-sig") as f:
        for satir in f:
            satir = satir.strip()
            if satir.startswith(anahtar + "="):
                return satir.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def baglanti_adresi():
    return os.environ.get("HARFIYEN_DATABASE_URL") or _env_dosyasindan("HARFIYEN_DATABASE_URL")


def baglan():
    """Supabase Postgres'e bağlanır (psycopg 3). Bağlantı nesnesi con.execute(...) destekler."""
    adres = baglanti_adresi()
    if not adres:
        sys.exit("HARFIYEN_DATABASE_URL tanımlı değil. Depo kökündeki .env dosyasına "
                 "HARFIYEN_DATABASE_URL=postgresql://... satırını ekle (Supabase > Connect > Session pooler).")
    try:
        import psycopg
    except ImportError:
        sys.exit('psycopg kurulu değil:  pip install "psycopg[binary]"')
    return psycopg.connect(adres)


def havuz_cevaplari(con):
    """Havuzdaki (aday, onaylı, reddedilmiş) tüm cevaplar."""
    return [r[0] for r in con.execute(f"SELECT cevap FROM {SORULAR}")]


def havuz_kayitlari(con, durumlar=("onaylandi", "aday")):
    satirlar = con.execute(
        f"SELECT id, {', '.join(HAVUZ_ALANLARI)} FROM {SORULAR} WHERE durum = ANY(%s) ORDER BY id",
        (list(durumlar),),
    ).fetchall()
    return [dict(zip(["id"] + HAVUZ_ALANLARI, r)) for r in satirlar]


def havuza_ekle(con, kayitlar, guncelle=False):
    """Kayıtları harfiyen_sorular'a yazar. Aynı cevap varsa: guncelle=False ise atlar, True ise günceller.
    Eklenen/güncellenen satır sayısını döndürür. commit çağıranın işidir."""
    if not kayitlar:
        return 0
    alanlar = ", ".join(HAVUZ_ALANLARI)
    yer = ", ".join(["%s"] * len(HAVUZ_ALANLARI))
    if guncelle:
        set_kismi = ", ".join(f"{a} = EXCLUDED.{a}" for a in HAVUZ_ALANLARI if a != "cevap")
        kosul = " OR ".join(f"{SORULAR}.{a} IS DISTINCT FROM EXCLUDED.{a}" for a in HAVUZ_ALANLARI if a != "cevap")
        catisma = f"ON CONFLICT (cevap) DO UPDATE SET {set_kismi} WHERE {kosul}"
    else:
        catisma = "ON CONFLICT (cevap) DO NOTHING"
    sql = f"INSERT INTO {SORULAR} ({alanlar}) VALUES ({yer}) {catisma}"
    n = 0
    with con.cursor() as cur:
        for k in kayitlar:
            cur.execute(sql, [k.get(a) for a in HAVUZ_ALANLARI])
            n += cur.rowcount
    return n
