#!/usr/bin/env python3
"""
Harfiyen'e özgün soru ekler. Sorular Ben Bilirim'den alınmaz ve oradaki sorular değiştirilmez;
sorular projedeki Claude sohbetinde yazılır, bu betik onları denetler ve oyuna ekler.

    python soru_uret.py kontrol ozgun_taslak.csv   # tanim,cevap sütunlu taslağı denetle, geçenleri listeye al
    python soru_uret.py ekle                       # uretilen_sorular.csv'yi oyuna ekle

"kontrol" üç şeye bakar: oyunun kuralları, cevabın elde zaten olup olmadığı ve TDK sözlüğü. Taslaktaki isteğe
bağlı "dogrulama" sütunu (kaynak bağlantısı gibi) listeye aynen geçer. "ekle" yalnızca yeni cevapları ekler,
oyundaki hiçbir soruyu değiştirmez.
"""
import argparse
import csv
import json
import os
import re
import sys

import bilirim as b

KLASOR = os.path.dirname(os.path.abspath(__file__))
SONUC_CSV = "uretilen_sorular.csv"
GECMIS_CSV = "uretim_gecmisi.csv"      # oyuna eklenenler
ALANLAR = ["tanim", "cevap", "tur", "kategori", "dogrulama"]


def csv_oku(yol):
    if not os.path.exists(yol):
        return []
    with open(yol, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def csv_yaz(yol, satirlar):
    with open(yol, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, ALANLAR, extrasaction="ignore")
        w.writeheader()
        w.writerows(satirlar)


def eldeki_cevaplar():
    """Ben Bilirim'den gelen, oyunda olan ve daha önce üretilen bütün cevaplar."""
    sorular = csv_oku("sorular.csv")
    cevaplar = [s["cevap"] for yol in (b.DUZELTILENLER_CSV, SONUC_CSV, GECMIS_CSV) for s in csv_oku(yol)]
    cevaplar += [s["cevap"] for s in sorular]
    # Boşluk doldurma cevapları havuza kısaltılarak girer; o halini de say
    cevaplar += [b.bosluk_duzelt(s["soru"], s["cevap"])[1] for s in sorular if "..." in s["soru"]]
    havuz = os.path.join(KLASOR, "..", "..", "havuz.jsonl")
    if os.path.exists(havuz):
        with open(havuz, encoding="utf-8") as f:
            cevaplar += [json.loads(satir)["cevap"] for satir in f if satir.strip()]
    return {b.sozluk_anahtari(c) for c in cevaplar}


def kontrol(yol):
    taslak = csv_oku(yol)
    if not taslak:
        sys.exit(f"{yol} yok ya da boş.")
    elde, sozluk, gecen = eldeki_cevaplar(), b.Sozluk(), []
    for s in taslak:
        tanim = re.sub(r"\s+", " ", s["tanim"]).strip()
        k, neden = b.harfiyen_kaydi(tanim, s["cevap"], s.get("kategori"), kaynak="uretim")
        if k and b.sozluk_anahtari(k["cevap"]) in elde:
            k, neden = None, "bu cevap elde zaten var"
        if not k:
            print(f"  Elendi: {s['cevap']} ({neden})")
            continue
        elde.add(b.sozluk_anahtari(k["cevap"]))
        durum, oneri = sozluk.bak(k["tanim"], k["cevap"])
        if durum == "duzelt":
            print(f"  Yazıma bak: {k['cevap']} (sözlükte: {oneri})")
        dogrulama = s.get("dogrulama") or {"dogru": "TDK sözlüğü"}.get(durum) or (
            "yazımı TDK'da var, anlamına bak" if b.sozluk_anahtari(k["cevap"]) in sozluk.basliklar else "elle bak")
        gecen.append({**k, "dogrulama": dogrulama})
    csv_yaz(SONUC_CSV, csv_oku(SONUC_CSV) + gecen)
    print(f"{len(gecen)} soru {SONUC_CSV} dosyasına eklendi, {len(taslak) - len(gecen)} soru elendi.")


def ekle():
    satirlar = csv_oku(SONUC_CSV)
    if not satirlar:
        sys.exit(f"{SONUC_CSV} yok ya da boş.")
    con = b.db_ac()
    havuz = {b.norm(c) for c in b.hdb.havuz_cevaplari(con)}  # reddedilenler de: tekrar eklenmesin
    eklenecek, gecmis = [], []
    for s in satirlar:
        k, neden = b.harfiyen_kaydi(s["tanim"], s["cevap"], s["kategori"], guven="onayli", kaynak="uretim")
        if k and b.norm(k["cevap"]) in havuz:
            k, neden = None, "oyunda zaten var"
        if not k:
            print(f"  Atlandı: {s['cevap']} ({neden})")
            continue
        havuz.add(b.norm(k["cevap"]))
        eklenecek.append({**k, "durum": "onaylandi"})
        gecmis.append(s)
    b.hdb.havuza_ekle(con, eklenecek)
    con.commit()
    csv_yaz(GECMIS_CSV, csv_oku(GECMIS_CSV) + gecmis)
    os.remove(SONUC_CSV)
    print(f"{len(eklenecek)} yeni soru oyuna eklendi, {len(satirlar) - len(eklenecek)} soru atlandı.")


def main():
    p = argparse.ArgumentParser(description="Harfiyen'e özgün soru ekler")
    alt = p.add_subparsers(dest="komut", required=True)
    k = alt.add_parser("kontrol", help="taslağı denetle, geçenleri uretilen_sorular.csv'ye al")
    k.add_argument("yol")
    alt.add_parser("ekle", help="uretilen_sorular.csv'yi oyuna ekle")
    a = p.parse_args()
    if a.komut == "kontrol":
        a.yol = os.path.abspath(a.yol)
    os.chdir(KLASOR)
    kontrol(a.yol) if a.komut == "kontrol" else ekle()


if __name__ == "__main__":
    main()
