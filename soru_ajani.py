"""
Soru Ajanı (Yerel / Offline Mod)
Harici API veya internet bağlantısı gerektirmeden çalışır.
Zengin Türkçe soru deposundan kurallara uygun soruları süzer,
denetler ve Supabase'deki harfiyen_sorular tablosuna (onaylı olarak) yazar.

Komut Satırı Kullanımı:
  python soru_ajani.py --kategori kelime --adet 20 --zorluk orta
  python soru_ajani.py --kategori hepsi --adet 50
"""

import argparse
import json
import os
import random
import re
from pathlib import Path

PUAN = {"kolay": 30, "orta": 40, "zor": 50}

# ---------- Yerel Soru Kataloğu (Örnek Depo) ----------
YEREL_KATALOG = [
    # --- KELİME (4 - 9 Harf) ---
    {"kategori": "kelime", "tanim": "Genellikle iki direkli, ahşap gövdeli yelkenli deniz aracıdır", "cevap": "GULET", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Toprağa dikilerek yetişmesi sağlanan genç ağaçtır", "cevap": "FİDAN", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Yaprakları sert, meyvesi ceviz büyüklüğünde olan bir narenciyedir", "cevap": "TURUNÇ", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Gök cisimlerini ve uzay boşluğunu inceleyen bilim dalıdır", "cevap": "ASTRONOMİ", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Bir dağın tepesinden yuvarlanarak büyüyen büyük kar kütlesidir", "cevap": "ÇIĞ", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Güneş sistemindeki halkalarıyla ünlü en büyük ikinci gezegendir", "cevap": "SATÜRN", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Gemilerin açıkta dalgalardan korunarak demirledikleri doğal veya yapay sığınaktır", "cevap": "LİMAN", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Denizlerde yön bulmaya yarayan, manyetik ibreli seyir aletidir", "cevap": "PUSULA", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Cacabey Medresesi'nin bulunduğu İç Anadolu ilimizdir", "cevap": "KIRŞEHİR", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Çok yüksekten köpürerek dökülen büyük akarsu çağıltısıdır", "cevap": "ŞELALE", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Gözdeki görüntüyü beyne ileten sinir tabakasıdır", "cevap": "RETİNA", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "İnsan iskeletindeki en uzun ve güçlü uyluk kemiğidir", "cevap": "FEMUR", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Bitkilerde güneş ışığıyla besin üretimini sağlayan yeşil maddedir", "cevap": "KLOROFİL", "zorluk": "zor"},
    {"kategori": "kelime", "tanim": "Işığın saydam bir ortamdan diğerine geçerken yön değiştirmesidir", "cevap": "KIRILMA", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Elektrik akım şiddetinin uluslararası birimidir", "cevap": "AMPER", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Tarihte ilk parayı basarak ticarette kullanan Anadolu uygarlığıdır", "cevap": "LİDYA", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Atmosferdeki su buharının yoğunlaşarak havada asılı kalmasıyla oluşan sis türüdür", "cevap": "PUS", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Bir eserin taklit edilerek izinsiz çoğaltılması suçudur", "cevap": "KORSAN", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Gözleri kamaştıracak kadar parlak olan gök parıltısıdır", "cevap": "ŞİMŞEK", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Deniz tabanında meydana gelen deprem sonucu oluşan devasa dalgadır", "cevap": "TSUNAMİ", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Eski dilde yerçekimi kuvvetini ifade eden terimdir", "cevap": "CAZİBE", "zorluk": "zor"},
    {"kategori": "kelime", "tanim": "Vücutta kanı filtre ederek idrar üreten fasulye biçimli organdır", "cevap": "BÖBREK", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Güneş tutulması sırasında ayın arkasında görülen parlak gaz tabakasıdır", "cevap": "KORONA", "zorluk": "zor"},
    {"kategori": "kelime", "tanim": "Halk ozanlarının şiirlerini saz eşliğinde söylediği geleneksel buluşmadır", "cevap": "AŞIKLIK", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Tiyatroda oyuncunun sahnede tek başına kendi kendine konuşmasıdır", "cevap": "MONOLOG", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Akdeniz ile Ege Denizi'ni birbirine bağlayan tarihi yarımadamızdır", "cevap": "DATÇA", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Nemrut Dağı'ndaki devasa heykelleri inşa ettiren antik krallıktır", "cevap": "KOMMAGENE", "zorluk": "zor"},
    {"kategori": "kelime", "tanim": "Gözün renkli kısmına verilen anatomik isimdir", "cevap": "İRİS", "zorluk": "kolay"},
    {"kategori": "kelime", "tanim": "Ses dalgalarının frekansını ölçmede kullanılan temel birimdir", "cevap": "HERTZ", "zorluk": "orta"},
    {"kategori": "kelime", "tanim": "Mimar Sinan'ın 'ustalık eserim' olarak nitelendirdiği Edirne'deki camidir", "cevap": "SELİMİYE", "zorluk": "orta"},

    # --- DEYİM & KALIP İFADE ---
    {"kategori": "deyim", "tanim": "Ne çok iyi ne de çok kötü anlamına gelen onay ifadesidir", "cevap": "EH İŞTE", "zorluk": "kolay"},
    {"kategori": "deyim", "tanim": "Çok sevinmek ve aşırı coşku duymak anlamındaki deyimdir", "cevap": "ETEKLLERİ ZİL ÇALMAK", "zorluk": "orta"},
    {"kategori": "deyim", "tanim": "Bir işi özensiz ve gelişigüzel yapıp savsaklamak anlamındadır", "cevap": "BAŞTAN SAVMAK", "zorluk": "orta"},
    {"kategori": "deyim", "tanim": "Çok öfkelenmek ve kendini tutamayacak duruma gelmektir", "cevap": "KÜPLERE BİNMEK", "zorluk": "kolay"},
    {"kategori": "deyim", "tanim": "Belli etmeden, gizlice bir konuşmayı dinleme durumudur", "cevap": "KULAK MİSAFİRİ", "zorluk": "orta"},
    {"kategori": "deyim", "tanim": "Çok az ve yetersiz miktarda verilen yiyecek veya hisse içindir", "cevap": "DEVEDE KULAK", "zorluk": "kolay"},
    {"kategori": "deyim", "tanim": "Çok çalışıp aşırı gayret göstermek anlamında kullanılan deyimdir", "cevap": "DİRSEK ÇÜRÜTMEK", "zorluk": "orta"},
    {"kategori": "deyim", "tanim": "Bir sırrı veya saklanan gerçeği istemeden ağzından kaçırmaktır", "cevap": "POT KIRMAK", "zorluk": "kolay"},
    {"kategori": "deyim", "tanim": "Çok telaşlanmak, telaşla nereye gideceğini bilememektir", "cevap": "AYAĞI DOLANMAK", "zorluk": "orta"},
    {"kategori": "deyim", "tanim": "Hiçbir engelden korkmadan büyük bir tehlikeye gözü kapalı girmektir", "cevap": "ATEŞLE OYNAMAK", "zorluk": "kolay"},
    {"kategori": "deyim", "tanim": "Bir kimsenin veya yerin kusurlarını örtmeye çalışmaktır", "cevap": "SÜT DÖKMÜŞ KEDİ", "zorluk": "orta"},
    {"kategori": "deyim", "tanim": "Hiç beklenmedik anda çok büyük bir kazanç veya şans elde etmektir", "cevap": "TURNAMAYI GÖZÜNDEN VURMAK", "zorluk": "zor"},
    {"kategori": "deyim", "tanim": "Gereksiz yere lafı uzatarak asıl konudan uzaklaşmaktır", "cevap": "LÂFİ GÜZAF", "zorluk": "zor"},

    # --- ŞARKI SÖZÜ YAZARI & SANATÇI ---
    {"kategori": "sarki_sozu_yazari", "tanim": "'Gülpembe', 'Dönence' ve 'Arkadaşım Eşek' şarkılarının unutulmaz bestecisidir", "cevap": "BARIŞ MANÇO", "zorluk": "kolay"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Firuze', 'Sen Ağlama' ve 'Geri Dön' eserlerinin söz yazarı Minik Serçe lakaplı sanatçıdır", "cevap": "SEZEN AKSU", "zorluk": "kolay"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Resimdeki Gözyaşları' ve 'Tamirci Çırağı' şarkılarıyla tanınan Anadolu rock efsanesidir", "cevap": "CEM KARACA", "zorluk": "kolay"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Kum Gibi', 'Kafama Sıkar Giderim' eserlerinin söz ve müzik sahibi özgün müzik sanatçısıdır", "cevap": "AHMET KAYA", "zorluk": "kolay"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Gönül Dağı', 'Zahidem' ve 'Mühür Gözlüm' türkülerinin efsanevi Bozkırın Tezenesi ozanıdır", "cevap": "NEŞET ERTAŞ", "zorluk": "kolay"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Kara Tren' ve 'Yolun Sonu Görünüyor' gibi unutulmaz eserlerin bestecisidir", "cevap": "ÖZHAN EREN", "zorluk": "orta"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Ayrılık', 'Unutamadım' gibi popüler şarkıların sözlerini yazan ünlü şairimizdir", "cevap": "ÜMİT YAŞAR OĞUZCAN", "zorluk": "zor"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Ben Yoruldum Hayat' şarkısının söz ve müzik yazarı Karadenizli sanatçıdır", "cevap": "MÜMİN SARIKAYA", "zorluk": "orta"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Islak Islak' ve 'Amasra' şarkılarıyla tanınan merhum rock sanatçımızdır", "cevap": "BARIŞ AKARSU", "zorluk": "kolay"},
    {"kategori": "sarki_sozu_yazari", "tanim": "'Dostum Dostum' ve 'Uzun İnce Bir Yoldayım' deyişlerinin büyük halk ozanıdır", "cevap": "AŞIK VEYSEL", "zorluk": "kolay"},
]


# ---------- Yardımcılar ----------

def tr_buyuk(metin: str) -> str:
    return metin.replace("i", "İ").replace("ı", "I").upper().strip()


def harf_deseni(cevap: str) -> str:
    """'EH İŞTE' -> '2+4'"""
    return "+".join(str(len(k)) for k in cevap.split())


def normalize(cevap: str) -> str:
    return re.sub(r"\s+", " ", tr_buyuk(cevap))


def kok_geciyor_mu(tanim: str, cevap: str) -> bool:
    """Cevabın sözcüklerinden biri (en az 4 harf) tanımda geçiyorsa True."""
    t = tr_buyuk(tanim)
    for kelime in cevap.split():
        if len(kelime) >= 4 and kelime[:4] in t:
            return True
    return False


def havuz_oku() -> list[dict]:
    """Supabase'deki havuzun tüm cevapları (aday/onaylı/reddedilmiş)."""
    import harfiyen_db
    con = harfiyen_db.baglan()
    try:
        return [{"cevap": c} for c in harfiyen_db.havuz_cevaplari(con)]
    finally:
        con.close()


def havuza_ekle(sorular: list[dict]) -> int:
    import harfiyen_db
    con = harfiyen_db.baglan()
    try:
        n = harfiyen_db.havuza_ekle(con, sorular)
        con.commit()
        return n
    finally:
        con.close()


# ---------- Soru Seçimi ve Denetimi ----------

def soru_uret(kategori: str = "hepsi", adet: int = 24, zorluk: str = "hepsi",
              kaydet: bool = True) -> list[dict]:
    """
    Yerel katalogdan kriterlere uygun soruları seçer,
    kurallara göre denetler ve havuz dosyasına yazar.
    """
    havuz = havuz_oku()
    gorulen = {normalize(s["cevap"]) for s in havuz}

    adaylar = [s for s in YEREL_KATALOG]
    random.shuffle(adaylar)

    secilenler: list[dict] = []

    for item in adaylar:
        if len(secilenler) >= adet:
            break

        kat = item.get("kategori", "")
        if kategori not in ("hepsi", "all") and kat != kategori:
            continue

        zor = item.get("zorluk", "orta")
        if zorluk not in ("hepsi", "all") and zor != zorluk:
            continue

        cevap = normalize(item.get("cevap", ""))
        tanim = item.get("tanim", "").strip()

        if not cevap or not tanim:
            continue

        if cevap in gorulen:
            continue

        # Yerel denetim: kök tanımda geçmemeli
        if kok_geciyor_mu(tanim, cevap):
            continue

        soru_kaydi = {
            "kategori": kat,
            "tanim": tanim,
            "cevap": cevap,
            "harf_deseni": harf_deseni(cevap),
            "harf_sayisi": len(cevap.replace(" ", "")),
            "zorluk": zor,
            "puan": PUAN.get(zor, 40),
            "durum": "onaylandi",
        }

        secilenler.append(soru_kaydi)
        gorulen.add(cevap)

    if kaydet and secilenler:
        havuza_ekle(secilenler)

    return secilenler


# ---------- Komut Satırı ----------

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Yerel Tanım Sorusu Ajanı")
    p.add_argument("--kategori", default="hepsi",
                   choices=["hepsi", "kelime", "deyim", "sarki_sozu_yazari"])
    p.add_argument("--adet", type=int, default=24)
    p.add_argument("--zorluk", default="hepsi",
                   choices=["hepsi", "kolay", "orta", "zor"])
    p.add_argument("--kaydetme", action="store_true", help="Havuza yazma, sadece ekranda göster")
    args = p.parse_args()

    sonuc = soru_uret(args.kategori, args.adet, args.zorluk, kaydet=not args.kaydetme)
    print(f"\n--- {len(sonuc)} Soru Seçildi ve Denetlendi ---")
    for s in sonuc:
        print(f"[{s['harf_sayisi']} Harf / {s['puan']} Puan] {s['tanim']}")
        print(f"   -> {s['cevap']} ({s['harf_deseni']})\n")

    if not args.kaydetme:
        print("Sorular Supabase'deki harfiyen_sorular tablosuna eklendi.")
