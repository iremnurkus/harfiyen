#!/usr/bin/env python3
"""
Harfiyen soru havuzunu Supabase (harfiyen_sorular tablosu) ile eşitler.

Oyun soruları artık Supabase'den okur. havuz.jsonl'ı elle düzenlemeye devam edersen
değişikliği oyuna göndermek için:

    python havuz_esitle.py yukle                 # havuz.jsonl + havuz_aday.jsonl -> Supabase
    python havuz_esitle.py yukle --dosya baska.jsonl
    python havuz_esitle.py indir                 # Supabase'deki onaylı sorular -> havuz.jsonl (yedek/düzenleme için)
    python havuz_esitle.py bilirim-db api/soru-ajani/bilirim_sorular.db   # eski SQLite verisini bir kez taşı

"yukle" aynı cevaplı soruyu günceller, yenileri ekler; dosyada olmayan soruları silmez.
API havuzu birkaç dakikada bir yeniden okur, yeniden başlatmak gerekmez.
"""
import argparse
import json
import os
import sqlite3

import harfiyen_db as db

KOK = os.path.dirname(os.path.abspath(__file__))


def jsonl_oku(yol):
    if not os.path.exists(yol):
        return []
    with open(yol, encoding="utf-8-sig") as f:
        return [json.loads(s) for s in f if s.strip()]


def yukle(dosyalar):
    con = db.baglan()
    toplam = 0
    for yol, varsayilan_durum in dosyalar:
        kayitlar = jsonl_oku(yol)
        if not kayitlar:
            print(f"- {yol}: dosya yok ya da boş, atlandı")
            continue
        for k in kayitlar:
            k.setdefault("durum", varsayilan_durum)
            k["cevap"] = (k.get("cevap") or "").strip()
        kayitlar = [k for k in kayitlar if k["cevap"] and (k.get("tanim") or "").strip()]
        # Aday dosyası, onaylanmış bir soruyu tekrar adaya düşürmesin
        n = db.havuza_ekle(con, kayitlar, guncelle=(varsayilan_durum == "onaylandi"))
        con.commit()
        toplam += n
        print(f"- {yol}: {len(kayitlar)} satır okundu, {n} soru eklendi/güncellendi")
    onayli = con.execute(f"SELECT COUNT(*) FROM {db.SORULAR} WHERE durum = 'onaylandi'").fetchone()[0]
    aday = con.execute(f"SELECT COUNT(*) FROM {db.SORULAR} WHERE durum = 'aday'").fetchone()[0]
    print(f"Supabase havuzu: {onayli} onaylı, {aday} aday soru.")


def indir(yol):
    con = db.baglan()
    kayitlar = db.havuz_kayitlari(con, ("onaylandi",))
    with open(yol, "w", encoding="utf-8", newline="\n") as f:
        for k in kayitlar:
            k.pop("id", None)
            if not k.get("guven"):
                k.pop("guven", None)
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    print(f"{len(kayitlar)} onaylı soru yazıldı: {yol}")


def bilirim_db(sqlite_yolu):
    if not os.path.exists(sqlite_yolu):
        raise SystemExit(f"Dosya bulunamadı: {sqlite_yolu}")
    eski = sqlite3.connect(sqlite_yolu)
    con = db.baglan()
    videolar = eski.execute("SELECT video_id, baslik, islendi FROM videolar").fetchall()
    sorular = eski.execute(
        "SELECT id, video_id, soru, cevap, kategori, puan, guven, soru_norm FROM sorular ORDER BY id"
    ).fetchall()
    with con.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {db.BILIRIM_VIDEOLAR} (video_id, baslik, islendi) VALUES (%s, %s, %s) "
            "ON CONFLICT (video_id) DO UPDATE SET baslik = EXCLUDED.baslik, islendi = EXCLUDED.islendi",
            videolar,
        )
        cur.executemany(
            f"INSERT INTO {db.BILIRIM_SORULAR} (id, video_id, soru, cevap, kategori, puan, guven, soru_norm) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            sorular,
        )
        # Kimlik sayacını eski en büyük id'nin ardına taşı
        cur.execute(
            f"SELECT setval(pg_get_serial_sequence('{db.BILIRIM_SORULAR}', 'id'), "
            f"GREATEST((SELECT COALESCE(MAX(id), 0) FROM {db.BILIRIM_SORULAR}), 1))"
        )
    con.commit()
    print(f"{len(videolar)} video ve {len(sorular)} soru Supabase'e aktarıldı.")


def main():
    p = argparse.ArgumentParser(description="Harfiyen soru havuzunu Supabase ile eşitle")
    alt = p.add_subparsers(dest="komut", required=True)
    y = alt.add_parser("yukle", help="jsonl dosyalarını Supabase'e yükle")
    y.add_argument("--dosya", action="append",
                   help="yüklenecek jsonl (verilmezse havuz.jsonl ve havuz_aday.jsonl)")
    i = alt.add_parser("indir", help="Supabase'deki onaylı soruları havuz.jsonl'a yaz")
    i.add_argument("--dosya", default=os.path.join(KOK, "havuz.jsonl"))
    b = alt.add_parser("bilirim-db", help="eski bilirim_sorular.db (SQLite) verisini Supabase'e taşı")
    b.add_argument("yol", nargs="?", default=os.path.join(KOK, "api", "soru-ajani", "bilirim_sorular.db"))

    arg = p.parse_args()
    if arg.komut == "yukle":
        if arg.dosya:
            dosyalar = [(d, "onaylandi") for d in arg.dosya]
        else:
            dosyalar = [(os.path.join(KOK, "havuz.jsonl"), "onaylandi"),
                        (os.path.join(KOK, "havuz_aday.jsonl"), "aday")]
        yukle(dosyalar)
    elif arg.komut == "indir":
        indir(arg.dosya)
    elif arg.komut == "bilirim-db":
        bilirim_db(arg.yol)


if __name__ == "__main__":
    main()
