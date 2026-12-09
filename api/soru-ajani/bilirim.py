#!/usr/bin/env python3
"""
Ben Bilirim: oynatma listesinden otomatik soru-cevap çıkarıcı (v2)

Kurulum (varsayılan mod ücretsiz, yapay zeka ve API anahtarı gerektirmez):
    pip install yt-dlp youtube-transcript-api

Tek komutla tüm süreç (liste -> transkript -> kurallarla soru çıkarma -> CSV):
    python bilirim.py otomatik "https://www.youtube.com/playlist?list=PLFHwze3b-3Ls" --limit 5
    (--limit: bu çalıştırmada en fazla N YENİ video. Her çalıştırma listede kaldığı yerden devam eder.)

Çıkarma modu (BILIRIM_SAGLAYICI ortam değişkeni):
    kural      varsayılan; ücretsiz, hızlı, kural tabanlı
    ollama     yerel yapay zeka modeli (ücretsiz, güçlü bilgisayar ister)
    anthropic  Claude API (ücretli, en doğru; pip install anthropic + ANTHROPIC_API_KEY)

Diğer komutlar:
    python bilirim.py dosya transkript.txt --baslik "Bölüm 1"   # elle kopyalanmış transkript
    python bilirim.py disa-aktar sorular.csv                    # tüm soruları CSV yap
    python bilirim.py sor 5 --kategori Tarih                    # quiz modu
    python bilirim.py ara "osmanlı"
    python bilirim.py istatistik
"""
import argparse
import collections
import csv
import glob
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import tempfile
import time

DB_YOLU = os.environ.get("BILIRIM_DB", "bilirim_sorular.db")
CACHE_KLASORU = "transkriptler"
MODEL = os.environ.get("BILIRIM_MODEL", "claude-sonnet-5-5")
# Ücretsiz mod: BILIRIM_SAGLAYICI=ollama  (model yerel bilgisayarda çalışır, API anahtarı gerekmez)
SAGLAYICI = os.environ.get("BILIRIM_SAGLAYICI", "kural")   # kural (varsayılan, ücretsiz) | ollama | anthropic
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
PARCA_KARAKTER = 3000 if SAGLAYICI == "ollama" else 6000   # küçük modeller kısa parçada daha iyi
ORTUSME_SATIR = 8         # parçalar arası örtüşme (sınırda kesilen soruları kaçırmamak için)

# ------------------------------------------------------------------ metin temizliği
# Elle kopyalanan transkriptlerdeki "0:1515 saniye" / "1:031 dakika 3 saniye" öneklerini siler
ZAMAN_RE = re.compile(r"^\d+:\d{2}(?:\d+ dakika(?: \d+ saniye)?|\d+ saniye)")
ETIKET_RE = re.compile(r"\[[^\]]{1,30}\]")  # [alkış], [müzik], [zil sesi] ...


def temizle(metin):
    """Zaman damgası ve [alkış] gibi etiketleri atıp satır listesi döndürür."""
    satirlar = []
    for s in metin.splitlines():
        s = ZAMAN_RE.sub("", s.strip())
        s = ETIKET_RE.sub("", s).replace(">>", " ").strip()  # ">>" = konuşmacı değişimi işareti
        if s:
            satirlar.append(s)
    return satirlar


def parcala(satirlar):
    """Satır sınırlarında bölünen, birbiriyle örtüşen parçalar üretir."""
    i = 0
    while i < len(satirlar):
        j, n = i, 0
        while j < len(satirlar) and (n < PARCA_KARAKTER or j == i):
            n += len(satirlar[j]) + 1
            j += 1
        yield "\n".join(satirlar[i:j])
        if j >= len(satirlar):
            break
        i = max(j - ORTUSME_SATIR, i + 1)


def norm(s):
    """Aynı sorunun tekrarını yakalamak için normalize eder."""
    s = s.replace("İ", "i").replace("I", "ı").lower()
    s = re.sub(r"[^\w\s]", "", s)
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------------ veritabanı
def db_ac():
    con = sqlite3.connect(DB_YOLU)
    con.execute(
        """CREATE TABLE IF NOT EXISTS videolar (
            video_id TEXT PRIMARY KEY, baslik TEXT, islendi INTEGER DEFAULT 0)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS sorular (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            video_id TEXT, soru TEXT, cevap TEXT, kategori TEXT, puan INTEGER,
            guven TEXT DEFAULT 'yuksek', soru_norm TEXT UNIQUE)"""
    )
    con.commit()
    return con


def soru_ekle(con, video_id, s):
    """Soruyu kaydeder; yeni eklendiyse id döner, tekrarsa None."""
    soru, cevap = s["soru"].strip(), s["cevap"].strip()
    try:
        puan = int(s.get("puan")) if s.get("puan") not in (None, "") else None
    except (TypeError, ValueError):
        puan = None
    guven = "dusuk" if s.get("guven") == "dusuk" else "yuksek"
    cur = con.execute(
        "INSERT OR IGNORE INTO sorular(video_id, soru, cevap, kategori, puan, guven, soru_norm) "
        "VALUES (?,?,?,?,?,?,?)",
        (video_id, soru, cevap, s.get("kategori") or "Diğer", puan, guven, norm(soru)),
    )
    return cur.lastrowid if cur.rowcount else None


# ----------------------------------------------------------- playlist ve transkript
def playlist_videolari(url):
    import yt_dlp

    opts = {"extract_flat": True, "quiet": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        bilgi = ydl.extract_info(url, download=False)
    return [(e["id"], e.get("title", "")) for e in (bilgi.get("entries") or []) if e and e.get("id")]


def _api_transkript(video_id):
    from youtube_transcript_api import YouTubeTranscriptApi

    if hasattr(YouTubeTranscriptApi, "get_transcript"):  # 0.x sürüm
        parcalar = YouTubeTranscriptApi.get_transcript(video_id, languages=["tr"])
        return "\n".join(p["text"] for p in parcalar)
    parcalar = YouTubeTranscriptApi().fetch(video_id, languages=["tr"])  # 1.x sürüm
    return "\n".join(p.text for p in parcalar)


def _ytdlp_transkript(video_id):
    """youtube-transcript-api çalışmazsa yt-dlp ile otomatik altyazıyı indirir."""
    import yt_dlp

    with tempfile.TemporaryDirectory() as d:
        opts = {
            "skip_download": True, "writeautomaticsub": True, "writesubtitles": True,
            "subtitleslangs": ["tr"], "subtitlesformat": "vtt", "quiet": True,
            "outtmpl": os.path.join(d, "%(id)s"),
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
        dosyalar = glob.glob(os.path.join(d, "*.vtt"))
        if not dosyalar:
            raise RuntimeError("Türkçe altyazı bulunamadı")
        satirlar, onceki = [], None
        with open(dosyalar[0], encoding="utf-8") as f:
            for s in f:
                s = s.strip()
                if not s or s.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in s:
                    continue
                s = re.sub(r"<[^>]+>", "", s).strip()
                if s and s != onceki:
                    satirlar.append(s)
                    onceki = s
        return "\n".join(satirlar)


def transkript_al(video_id):
    os.makedirs(CACHE_KLASORU, exist_ok=True)
    yol = os.path.join(CACHE_KLASORU, f"{video_id}.txt")
    if os.path.exists(yol):
        with open(yol, encoding="utf-8") as f:
            return f.read()
    try:
        metin = _api_transkript(video_id)
    except Exception as e1:
        try:
            metin = _ytdlp_transkript(video_id)
        except Exception as e2:
            raise RuntimeError(f"{type(e1).__name__} / yt-dlp: {e2}")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)
    return metin


# ------------------------------------------------------------------------- LLM adımı
_client = None


def _ollama(prompt):
    import urllib.request

    veri = json.dumps({
        "model": OLLAMA_MODEL, "stream": False,
        "options": {"temperature": 0, "num_ctx": 8192},
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    istek = urllib.request.Request(
        OLLAMA_URL + "/api/chat", data=veri, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(istek, timeout=900) as r:
        return json.loads(r.read())["message"]["content"]


def _anthropic(prompt, max_tokens):
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    r = _client.messages.create(
        model=MODEL, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}]
    )
    return r.content[0].text


def llm(prompt, max_tokens=4000):
    for deneme in range(4):
        try:
            if SAGLAYICI == "ollama":
                return _ollama(prompt)
            return _anthropic(prompt, max_tokens)
        except Exception:
            if deneme == 3:
                raise
            time.sleep(2 ** (deneme + 1))


def json_ayikla(ham):
    ham = re.sub(r"^```(?:json)?|```$", "", ham.strip(), flags=re.MULTILINE).strip()
    eslesme = re.search(r"\[.*\]", ham, re.DOTALL)
    for aday in (ham, eslesme.group(0) if eslesme else None):
        if not aday:
            continue
        try:
            veri = json.loads(aday)
            if isinstance(veri, dict):  # küçük modeller bazen {"sorular": [...]} döndürür
                veri = next((v for v in veri.values() if isinstance(v, list)), [])
            return veri if isinstance(veri, list) else []
        except json.JSONDecodeError:
            continue
    return []


CIKARMA_PROMPTU = """Aşağıda "Ben Bilirim" bilgi yarışması programının otomatik altyazı transkripti var.
Görevin: yarışmada sorulan soruları ve DOĞRU cevaplarını çıkarmak.

SORU METNİ KURALLARI (konuşma gürültüsünü ele):
- "soru" alanına yalnızca sunucunun okuduğu soru cümlesini yaz.
- Şunları soru metnine KOYMA: harf tablosu girişi ("Yavuz'un Y'si", "Ceyhan'ın C'si"), yarışmacı adları,
  puan ve kategori duyurusu ("70 puan değerinde genel kültürden"), "Süremiz başladı", "Gelmedi",
  "Tüm butonlar aktif", puan durumu, tanışma, sohbet, şaka, reklam, alkış.
- Soru metnini ve cevabı aynı sözcüklerle koru; sadece altyazı hatalarını düzelt.
  Sunucunun "nokta nokta" demesi boşluk demektir, soruda "..." yaz.
- "kategori" ve "puan" bu duyurulardan alınır, soru metnine karışmaz. Kategori yoksa "Diğer".

CEVAP KURALLARI (yalnızca doğrulanmış cevap):
- Cevap, "Doğru mu?" sonrasında "Kutlarız / Tebrikler" ile onaylanan cevap veya sunucunun
  açıkça söylediği doğru cevap olmalı.
- Yanlış denemeleri ("Olmadı", "Hayır dediler", cevaptan sonra onay gelmeyen tahminler) cevap olarak ALMA.
- Doğru cevap transkriptte geçmiyorsa soruyu atla. Uydurma, kendi bilginle cevap ekleme.
- Altyazı özel isimleri bozmuş olabilir ("bir ayet" -> "Dirayet"). Bağlamla düzelt. Düzeltmeden
  emin değilsen "guven" alanına "dusuk" yaz, değilse "yuksek".

DİĞER:
- Parçanın başında veya sonunda yarım kalan soruları atla (örtüşen parça bunları yakalar).
- Görsel veya ses gerektiren sorular (ekrandaki resim, dinletilen müzik) metinle anlaşılmıyorsa atla.

SADECE bir JSON dizisi döndür, başka hiçbir şey yazma:
[{"soru": "...", "cevap": "...", "kategori": "...", "puan": 70, "guven": "yuksek"}]
Hiç soru yoksa [] döndür.

TRANSKRİPT:
__METIN__"""

DOGRULAMA_PROMPTU = """Aşağıda bir bilgi yarışmasından çıkarılmış soru-cevap çiftleri var. Cevaplar otomatik
altyazıdan geldiği için yazım hatası taşıyabilir. Her çifti kendi bilginle kontrol et.

- "dogru": soru ve cevap uyuşuyor.
- "duzelt": cevapta açık bir yazım/altyazı hatası var ("Kördüm" -> "Kördüğüm"). Düzeltilmiş cevabı "cevap" alanına yaz.
- "supheli": cevap soruyla uyuşmuyor gibi veya emin değilsin. Cevabı değiştirme.
Cevabı yalnızca yazım hatasını düzeltmek için değiştir, farklı bir cevap önerme.

SADECE JSON dizisi döndür: [{"id": 12, "durum": "dogru|duzelt|supheli", "cevap": "yalnızca duzelt için"}]

ÇİFTLER:
__LISTE__"""


def sorulari_cikar(parca):
    ham = llm(CIKARMA_PROMPTU.replace("__METIN__", parca))
    return [s for s in json_ayikla(ham) if isinstance(s, dict) and s.get("soru") and s.get("cevap")]


def dogrula(con, idler):
    for i in range(0, len(idler), 25):
        grup = idler[i : i + 25]
        satirlar = con.execute(
            f"SELECT id, soru, cevap FROM sorular WHERE id IN ({','.join('?' * len(grup))})", grup
        ).fetchall()
        liste = "\n".join(f"{r[0]} | {r[1]} | {r[2]}" for r in satirlar)
        for k in json_ayikla(llm(DOGRULAMA_PROMPTU.replace("__LISTE__", liste))):
            if not isinstance(k, dict) or "id" not in k:
                continue
            if k.get("durum") == "duzelt" and k.get("cevap"):
                con.execute("UPDATE sorular SET cevap=? WHERE id=?", (k["cevap"].strip(), k["id"]))
            elif k.get("durum") == "supheli":
                con.execute("UPDATE sorular SET guven='dusuk' WHERE id=?", (k["id"],))
        con.commit()


# ------------------------------------------------ kural tabanlı ayrıştırıcı (yapay zekasız, ücretsiz)
# Programın akışı sabittir:  harf tablosu -> "70 puan, genel kültür" -> SORU -> "Süremiz başladı"
#                            -> yanlış denemeler ("Olmadı") -> doğru cevap tekrarlanır -> "Kutlarız"
# Ayrıştırıcı bu çapaları kullanır: "Süremiz başladı" soruyu, "Kutlarız/Tebrikler" cevabı sınırlar.
BOL_RE = re.compile(r"(?<=[.?!])(?<![0-9]\.)\s+")          # "15. Yüzyıl"da bölmez
SURE_RE = re.compile(r"\bs[üu]remiz\s+ba[şs]l\w*|\bs[üu]re\s+ba[şs]l\w*", re.I)
ONAY_RE = re.compile(r"\b(kutlar[ıi]z|tebrikler|tebrik ederiz)\b", re.I)
RED_RE = re.compile(r"\b(olmad[ıi]|hay[ıi]r dediler|yanl[ıi][şs]|maalesef)\b", re.I)
DOGRUMU_RE = re.compile(r"\bdo[ğg]ru mu", re.I)
KATEGORI_IPUCU_RE = re.compile(
    r"(puan|ekranda|al[ıi]yoruz|al[ae]ca[ğg][ıi]z|geliyor|gelecek|kategori|devam ediyoruz|sorulmu[şs]|"
    r"buyursunlar|buyurun|harfi\b|[bB]ey['’]?(?:de|için)|hanım['’]?(?:da|için)|deyiz|dayız|arayaca[ğg][ıi]z|ilk sorusu|"
    r"al[ıi]r[ıi]z|tamaml[ıi]yoruz|harfimiz)",
    re.I,
)
PUAN_RE = re.compile(r"(\d+)\s*puan(?:\s*de[ğg]er\w*|l[ıi]\w*)", re.I)  # "70 puan değerinde", "60 puanlı" (toplam puan değil)
DURDUR_RE = re.compile(r"hay[ıi]rl[ıi] u[ğg]urlu|harf tablo|se[çc]iyor|se[çc]ecek")
HARF_RE = re.compile(r"\b[A-ZÇĞİÖŞÜ]'(?:s?[iıuü])\b")        # "Y'si", "D'i" (harf tablosu girişi)
AD = r"[A-ZÇĞİÖŞÜ][\wçğıöşü]*(?: [A-ZÇĞİÖŞÜ][\wçğıöşü]*)?"
BASLANGIC_RE = re.compile(
    rf"^(?:(?:buyurun|buyursunlar|evet|peki|şimdi|ve)\s+)*(?:{AD} (?:Hanım|Bey)(?:'\w+)?[,.]?\s*)*", re.I
)
DOLGU = {"evet", "doğru", "buyurun", "tebrikler", "kutlarız", "gelmedi", "peki", "süremiz başladı", "olmadı"}

KATEGORILER = [
    ("Genel kültür", r"genel k[üu]lt[üu]r"), ("Tescilli ürünler", r"tescilli"), ("Edebiyat", r"edebiyat"),
    ("Anlam bilgisi", r"anlam bilgisi"), ("Tabirler / Deyimler", r"tabir|deyim"), ("Bitkiler", r"bitki"),
    ("Fizik / Felsefe", r"fizik|felsefe"), ("Resim", r"resim"), ("Çalışma hayatı", r"[çc]al[ıi][şs]ma hayat"),
    ("Tarihi yapılar", r"tarihi yap"), ("Canlılar", r"canl[ıi]"), ("Müzik", r"m[üu]zik"),
    ("Oyuncular", r"oyuncu"), ("Temizlik", r"temizlik"), ("Coğrafya", r"co[ğg]rafya"),
    ("Kısaltmalar", r"k[ıi]saltma"), ("Doğru yazım", r"do[ğg]ru yaz[ıi]m"), ("Sanat", r"sanat"),
    ("Spor", r"spor|basketbol|futbol|atletizm|voleybol"), ("Sözler / Atasözleri", r"s[öo]zler|s[öo]z aray|atas[öo]z"),
    ("Yiyecekler", r"yiyecek|yemek"), ("Eğitim", r"e[ğg]itim"), ("Tarih", r"tarih"),
    ("Sinema", r"sinema|film"), ("Müzeler", r"m[üu]ze"), ("Bilim", r"bilim"), ("Özel günler", r"[öo]zel g[üu]n"),
    ("Kitaplar", r"kitap"), ("Aksesuar", r"aksesuar"), ("Benzetmeler", r"benzetme"),
]


def _cevap_adayi(c):
    """Cümleyi 'cevap gibi' temizler: baştaki 'Esma Hanım,' gibi hitapları ve noktalamayı atar."""
    c = BASLANGIC_RE.sub("", c.strip()).strip(" .,;:!?")
    kelime = len(c.split())
    if not c or kelime > 6 or c.lower() in DOLGU or re.search(r"\b(Hanım|Bey)\b", c):
        return None
    if re.search(r"\b(kutu|kutuyu|puan\w*|açalım|görelim|harf\w*|soru\w*|buton\w*)\b", c, re.I):
        return None  # "Bir kutu daha. Bir kutu daha." gibi sunucu dolguları
    return c


def _soru_duzelt(cumleler):
    s = " ".join(cumleler)
    s = re.sub(r"^(?:(?:efendim|şöyle|evet|buyursunlar|sorumuz|soru)[\s.,]+)+", "", s, flags=re.I)
    s = re.sub(r"\bnokta(?:[\s.,]+nokta)+\b", "...", s, flags=re.I)      # "nokta nokta nokta" -> "..."
    s = re.sub(r"\bnokta(?=[.?!]?$)", "...", s, flags=re.I)              # "Bozkır nokta." -> "Bozkır ..."
    s = re.sub(r"(?:\.\.\.[\s.]*){2,}", "... ", s).replace("... .", "...").replace("....", "...")
    return s[:1].upper() + s[1:]


def kural_cikar(metin):
    """Transkripti kurallarla ayrıştırır, [{soru, cevap, kategori, puan, guven}] döndürür."""
    cumleler = [c.strip() for c in BOL_RE.split(re.sub(r"\s+", " ", " ".join(temizle(metin)))) if c.strip()]
    capalar = [i for i, c in enumerate(cumleler) if SURE_RE.search(c)]
    sonuc = []
    for k, a in enumerate(capalar):
        sinir = capalar[k + 1] if k + 1 < len(capalar) else len(cumleler)

        # 1) Soru: "Süremiz başladı"dan geriye, kategori/puan duyurusuna kadar
        q, j = [], a - 1
        while j >= 0 and len(q) < 5:
            c = cumleler[j]
            if KATEGORI_IPUCU_RE.search(c) or ONAY_RE.search(c) or DURDUR_RE.search(c.lower()) or HARF_RE.search(c) or j in capalar:
                break
            q.insert(0, c)
            j -= 1
        soru = _soru_duzelt(q)
        if len(soru) < 15:
            continue
        duyuru = cumleler[max(0, j - 2) : j + 1] if j >= 0 else []
        puan = next((int(m.group(1)) for c in reversed(duyuru) if (m := PUAN_RE.search(c))), None)
        kategori = next((ad for c in reversed(duyuru) for ad, kalip in KATEGORILER if re.search(kalip, c, re.I)), "Diğer")

        # 2) Cevap: ilk "Kutlarız/Tebrikler"e kadar bak; son yanlış denemeden sonrasını değerlendir
        onay = next((i for i in range(a + 1, sinir) if ONAY_RE.search(cumleler[i])), None)
        if onay is None:
            continue  # kimse bilemedi / cevap açıklanmadı
        son_red = max([i for i in range(a + 1, onay + 1) if RED_RE.search(cumleler[i])] or [a])
        cevap, guven = None, "yuksek"
        for i in range(son_red + 1, onay):  # sunucu doğru cevabı iki kez söyler: "Rest. Rest."
            aday = _cevap_adayi(cumleler[i])
            sonraki = norm(cumleler[i + 1])
            if aday and len(norm(aday)) >= 3 and sonraki.startswith(norm(aday)):
                cevap = aday  # sonuncuyu al
            elif aday and len(sonraki.split()) <= 4 and len(sonraki) >= 3 and norm(aday).endswith(sonraki):
                cevap = _cevap_adayi(cumleler[i + 1]) or aday  # "Es Ezgi'nin günlüğü. Ezgi'nin günlüğü."
        if not cevap:  # tekrar yoksa "X doğru mu?" ya da "X. Doğru mu?" kalıbı (son denemeyi al)
            for d in range(onay, son_red, -1):
                m = DOGRUMU_RE.search(cumleler[d])
                if not m:
                    continue
                onceki = _cevap_adayi(cumleler[d][: m.start()])           # aynı cümlede: "Nuri Bey Geyve doğru mu?"
                if not onceki and d - 1 > son_red:
                    onceki = _cevap_adayi(cumleler[d - 1])                 # önceki cümlede: "Kabak tatlısı. Doğru mu?"
                if onceki:
                    cevap, guven = onceki, "dusuk"
                    break
        if cevap:
            sonuc.append({"soru": soru, "cevap": cevap, "kategori": kategori, "puan": puan, "guven": guven})
    return sonuc


def noktalamali_mi(metin):
    """Kural modu noktalama ister. Otomatik (ASR) altyazılar genelde noktalamasızdır (100 kelimede ~0, noktalamalıda ~20)."""
    kelime = max(len(metin.split()), 1)
    return 100 * len(re.findall(r"[.?!]", metin)) / kelime >= 5


# ---------------------------------------------------------------------- iş akışı
def metni_isle(con, video_id, baslik, metin, dogrula_et=True):
    """Bir transkriptten soruları çıkarıp kaydeder. Eklenen soru sayısını döndürür."""
    con.execute("INSERT OR IGNORE INTO videolar(video_id, baslik) VALUES (?,?)", (video_id, baslik))
    yeni, hata = [], False
    dogrula_et = dogrula_et and SAGLAYICI == "anthropic"  # kural/ollama modunda ikinci doğrulama yok
    if SAGLAYICI == "kural" and not noktalamali_mi(metin):
        print("  noktalamasız otomatik altyazı: kural modu bunda güvenilir değil, atlandı "
              "(BILIRIM_SAGLAYICI=ollama veya anthropic ile işlenebilir)")
        con.execute("UPDATE videolar SET islendi=2 WHERE video_id=?", (video_id,))
        con.commit()
        return 0
    if SAGLAYICI == "kural":
        parcalar = [None]
    else:
        parcalar = parcala(temizle(metin))
    for parca in parcalar:
        try:
            sorular = kural_cikar(metin) if parca is None else sorulari_cikar(parca)
            for s in sorular:
                sid = soru_ekle(con, video_id, s)
                if sid:
                    yeni.append(sid)
        except Exception as e:
            hata = True
            print(f"  parça hatası: {type(e).__name__}: {e}")
    con.commit()
    if dogrula_et and yeni:
        try:
            dogrula(con, yeni)
        except Exception as e:
            print(f"  doğrulama atlandı: {type(e).__name__}: {e}")
    if not hata:  # tüm parçalar başarılıysa video tamamlandı sayılır
        con.execute("UPDATE videolar SET islendi=1 WHERE video_id=?", (video_id,))
        con.commit()
    return len(yeni)


def disa_aktar(yol):
    con = db_ac()
    satirlar = con.execute(
        "SELECT v.baslik, s.kategori, s.puan, s.soru, s.cevap, s.guven "
        "FROM sorular s LEFT JOIN videolar v USING(video_id) ORDER BY s.id"
    ).fetchall()
    with open(yol, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel Türkçe karakterleri doğru açar
        w = csv.writer(f)
        w.writerow(["video", "kategori", "puan", "soru", "cevap", "guven"])
        w.writerows(satirlar)
    print(f"{len(satirlar)} soru yazıldı: {yol}")


# ------------------------------------------------- kullanılabilir hale getirme (temizlik + quiz)
GORSEL_RE = re.compile(r"ekrandaki|görseldeki|resimdeki|fotoğraftaki|logodaki|dinlediğiniz|dinleyeceğiniz|videoda|şu an ekran", re.I)


def tr_ilk_buyuk(s):
    """İlk harfi büyütür (Türkçe i -> İ, ı -> I)."""
    return s[:1].translate(str.maketrans({"i": "İ", "ı": "I"})).upper() + s[1:] if s else s


def temizle_db():
    """Otomatik düzeltmeler: boşluk/büyük harf, bozuk kayıtları ele, görsel gerektirenleri işaretle."""
    con = db_ac()
    sil = gorsel = duzeltilen = 0
    for sid, soru, cevap, guven in con.execute("SELECT id, soru, cevap, guven FROM sorular").fetchall():
        soru_t, cevap_t = soru.replace(">>", " "), cevap.replace(">>", " ")  # eski kayıtlardaki konuşmacı işareti
        s = tr_ilk_buyuk(re.sub(r"\s+", " ", soru_t).strip())
        c = tr_ilk_buyuk(re.sub(r"\s+", " ", cevap_t).strip(" .,;:"))
        if not c or len(s) < 20 or len(s) > 400 or len(c) > 60:
            con.execute("DELETE FROM sorular WHERE id=?", (sid,))
            sil += 1
            continue
        if (s, c) != (soru, cevap):
            con.execute("UPDATE sorular SET soru=?, cevap=? WHERE id=?", (s, c, sid))
            duzeltilen += 1
        if GORSEL_RE.search(s) and guven != "onayli":
            con.execute("UPDATE sorular SET guven='gorsel' WHERE id=?", (sid,))
            gorsel += 1
    con.commit()
    print(f"Temizlik: {duzeltilen} düzeltildi, {sil} bozuk kayıt silindi, {gorsel} görsel/sesli soru dışarıda bırakıldı.")


def incele():
    """⚠ işaretli (şüpheli) soruları tek tek gözden geçirip onayla / düzelt / sil."""
    con = db_ac()
    liste = con.execute("SELECT id, soru, cevap, kategori FROM sorular WHERE guven='dusuk' ORDER BY id").fetchall()
    if not liste:
        print("İncelenecek şüpheli soru yok.")
        return
    print(f"{len(liste)} şüpheli soru var.  Enter = doğru,  d = düzelt,  s = sil,  q = çık\n")
    for n, (sid, soru, cevap, kat) in enumerate(liste, 1):
        print(f"[{n}/{len(liste)}] ({kat})\n  Soru : {soru}\n  Cevap: {cevap}")
        k = input("  > ").strip().lower()
        if k == "q":
            break
        if k == "s":
            con.execute("DELETE FROM sorular WHERE id=?", (sid,))
        else:
            if k == "d":
                yeni_s = input("  Yeni soru (boş = aynı): ").strip() or soru
                yeni_c = input("  Yeni cevap (boş = aynı): ").strip() or cevap
                con.execute("UPDATE sorular SET soru=?, cevap=? WHERE id=?", (yeni_s, yeni_c, sid))
            con.execute("UPDATE sorular SET guven='onayli' WHERE id=?", (sid,))
        con.commit()
    print("İnceleme bitti. 'hazirla' komutuyla quiz sayfasını yenile.")


QUIZ_HTML = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ben Bilirim Soru Bankası</title>
<style>
:root{--bg:#f6f4ef;--card:#fff;--ink:#1d1d1f;--mut:#6b6b70;--acc:#b4381f;--ok:#1f7a45;--bad:#b3261e;--line:#e2dfd7}
@media (prefers-color-scheme:dark){:root{--bg:#161616;--card:#222;--ink:#f1f0ec;--mut:#9a9aa0;--acc:#ff7a5c;--ok:#4cc380;--bad:#ff6b61;--line:#333}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:640px;margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:4px 0 14px}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}select,input[type=number]{font:inherit;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
label.ck{display:flex;align-items:center;gap:6px;color:var(--mut);font-size:15px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px}
.meta{color:var(--mut);font-size:14px;margin-bottom:8px}.q{font-size:20px;margin:0 0 18px}
.ans{font-size:22px;font-weight:700;color:var(--acc);margin:6px 0 16px}
button{font:inherit;cursor:pointer;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:12px 16px}
button.p{background:var(--acc);border-color:var(--acc);color:#fff}button.ok{border-color:var(--ok);color:var(--ok)}button.bad{border-color:var(--bad);color:var(--bad)}
.row{display:flex;gap:10px;flex-wrap:wrap}.opt{display:block;width:100%;text-align:left;margin-bottom:10px}
.opt.dogru{background:var(--ok);border-color:var(--ok);color:#fff}.opt.yanlis{background:var(--bad);border-color:var(--bad);color:#fff}
.prog{height:6px;background:var(--line);border-radius:3px;margin-bottom:14px;overflow:hidden}.prog i{display:block;height:100%;background:var(--acc)}
.sup{color:var(--bad);font-size:13px}
</style></head><body><main>
<h1>Ben Bilirim Soru Bankası</h1>
<div class="bar">
<select id="kat"></select>
<select id="mod"><option value="kart">Kart (cevabı göster)</option><option value="coktan">Çoktan seçmeli</option></select>
<input id="adet" type="number" min="5" max="200" value="20" style="width:80px" title="Soru sayısı">
<label class="ck"><input id="supheli" type="checkbox"> şüpheli soruları da dahil et</label>
<button class="p" id="basla">Başla</button></div>
<div class="prog"><i id="pr" style="width:0%"></i></div>
<div id="alan"></div>
</main>
<script>
const VERI = __VERI__;
const $ = id => document.getElementById(id);
const karistir = a => { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
const katlar = ["Tümü", ...[...new Set(VERI.map(x => x.k))].sort((a, b) => a.localeCompare(b, "tr"))];
$("kat").innerHTML = katlar.map(k => `<option>${k}</option>`).join("");
let kuyruk = [], i = 0, dogru = 0, yanlislar = [];
function baslat() {
  let havuz = VERI.filter(x => ($("supheli").checked || !x.d) && ($("kat").value === "Tümü" || x.k === $("kat").value));
  kuyruk = karistir(havuz).slice(0, Math.max(1, +$("adet").value || 20)); i = 0; dogru = 0; yanlislar = [];
  if (!kuyruk.length) { $("alan").innerHTML = '<div class="card">Bu seçimde soru yok.</div>'; return; }
  goster();
}
function ilerle(bildi) { if (bildi) dogru++; else yanlislar.push(kuyruk[i]); i++; goster(); }
function sonuc() {
  $("pr").style.width = "100%";
  $("alan").innerHTML = `<div class="card"><div class="q">Sonuç: ${dogru} / ${kuyruk.length}</div>` +
    (yanlislar.length ? '<div class="meta">Bilemediklerin:</div>' + yanlislar.map(x => `<p>${x.s}<br><b>${x.c}</b></p>`).join("") : "<p>Hepsini bildin!</p>") +
    '<button class="p" onclick="baslat()">Yeni tur</button></div>';
}
function secenekler(x) {
  const ayni = karistir(VERI.filter(y => y.k === x.k && y.c !== x.c).map(y => y.c));
  const tum = karistir(VERI.filter(y => y.c !== x.c).map(y => y.c));
  const yanlis = [...new Set([...ayni, ...tum])].slice(0, 3);
  return karistir([x.c, ...yanlis]);
}
function goster() {
  if (i >= kuyruk.length) return sonuc();
  $("pr").style.width = (100 * i / kuyruk.length) + "%";
  const x = kuyruk[i], ust = `<div class="meta">${i + 1}/${kuyruk.length} · ${x.k}${x.p ? " · " + x.p + " puan" : ""} ${x.d ? '<span class="sup">⚠ doğrulanmadı</span>' : ""}</div><p class="q">${x.s}</p>`;
  if ($("mod").value === "kart") {
    $("alan").innerHTML = `<div class="card">${ust}<div id="cv"><button class="p" id="goster">Cevabı göster</button></div></div>`;
    $("goster").onclick = () => { $("cv").innerHTML = `<div class="ans">${x.c}</div><div class="row"><button class="ok" id="b1">Bildim</button><button class="bad" id="b2">Bilemedim</button></div>`; $("b1").onclick = () => ilerle(true); $("b2").onclick = () => ilerle(false); };
  } else {
    const ops = secenekler(x);
    $("alan").innerHTML = `<div class="card">${ust}${ops.map((o, n) => `<button class="opt" data-n="${n}">${o}</button>`).join("")}<div id="sn"></div></div>`;
    document.querySelectorAll(".opt").forEach(b => b.onclick = () => {
      const dog = ops[+b.dataset.n] === x.c;
      document.querySelectorAll(".opt").forEach(z => { z.disabled = true; if (ops[+z.dataset.n] === x.c) z.classList.add("dogru"); });
      if (!dog) b.classList.add("yanlis");
      $("sn").innerHTML = '<button class="p" id="sonra">Sonraki</button>'; $("sonra").onclick = () => ilerle(dog);
    });
  }
}
$("basla").onclick = baslat; baslat();
</script></body></html>
"""


def quiz_sayfasi(yol="quiz.html"):
    """Veritabanındaki soruları tek dosyalık, internetsiz çalışan bir quiz sayfasına çevirir."""
    con = db_ac()
    veri = [
        {"s": s, "c": c, "k": k or "Diğer", "p": p, "d": 1 if g == "dusuk" else 0}
        for s, c, k, p, g in con.execute(
            "SELECT soru, cevap, kategori, puan, guven FROM sorular WHERE guven IN ('yuksek','onayli','dusuk') ORDER BY id"
        )
    ]
    js = json.dumps(veri, ensure_ascii=False).replace("</", "<\\/")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(QUIZ_HTML.replace("__VERI__", js))
    print(f"Quiz sayfası hazır ({len(veri)} soru): {yol}  (çift tıklayıp tarayıcıda açabilirsin)")


# ------------------------------------------------------------ Harfiyen soru havuzu entegrasyonu
# Harfiyen: 24 harflik pano. Her kutunun cevabında o harf geçer. Tur 1: 4-8 harf (40-80 puan),
# tur 2: 9-15 harf (90-150 puan). Puan = harf sayısı x 10 (QuestionBank.cs hesaplar).
# DİKKAT: QuestionBank.cs havuz.jsonl'daki HER satırı yükler ("durum" alanına bakmaz), bu yüzden
# otomatik çıkarılan sorular önce havuz_aday.jsonl'a yazılır, onaylananlar havuz.jsonl'a geçer.
HARFIYEN_HARFLER = list("ABCÇDEFGHİKLMNOPRSŞTUÜYZ")
HARF_KUMESI = set("ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ ")
TUR_ARALIK = {1: (4, 8), 2: (9, 15)}


def tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


def havuz_yolu(acik=None):
    """havuz.jsonl yolu: --havuz, SORU_HAVUZ ortam değişkeni veya betikten yukarı doğru arama."""
    if acik:
        return os.path.abspath(acik)
    if os.environ.get("SORU_HAVUZ"):
        return os.path.abspath(os.environ["SORU_HAVUZ"])
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(5):
        aday = os.path.join(d, "havuz.jsonl")
        if os.path.exists(aday):
            return aday
        d = os.path.dirname(d)
    return None


def jsonl_oku(yol):
    if not os.path.exists(yol):
        return []
    with open(yol, encoding="utf-8-sig") as f:
        return [json.loads(s) for s in f if s.strip()]


def jsonl_yaz(yol, kayitlar, ekle=True):
    onceki_satir_sonu = True
    if ekle and os.path.exists(yol) and os.path.getsize(yol) > 0:
        with open(yol, "rb") as f:
            f.seek(-1, os.SEEK_END)
            onceki_satir_sonu = f.read(1) == b"\n"
    with open(yol, "a" if ekle else "w", encoding="utf-8", newline="\n") as f:
        if not onceki_satir_sonu:
            f.write("\n")
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")


def harfiyen_kaydi(soru, cevap, kategori="", guven="yuksek"):
    """Ben Bilirim sorusunu Harfiyen havuz kaydına çevirir. (kayıt, None) ya da (None, red nedeni)."""
    c = re.sub(r"\s+", " ", tr_buyuk(cevap)).strip(" .,;:!?\"'’")
    if not c or any(ch not in HARF_KUMESI for ch in c):
        return None, "cevapta rakam/özel karakter var"
    n = len(c.replace(" ", ""))
    if not 4 <= n <= 15:
        return None, "cevap 4-15 harf dışında"
    t = re.sub(r"\s+", " ", soru).strip()
    if "..." in t:  # rstrip'ten ÖNCE bak: sonda kalan "..." boşluk işaretidir
        return None, "boşluk doldurma sorusu"
    t = t.rstrip(".")
    if "?" in t:
        return None, "soru işareti içeriyor"
    if re.search(r"[.!]\s", t):
        return None, "birden fazla cümle"
    if not 20 <= len(t) <= 170:
        return None, "tanım çok kısa/uzun"
    if re.search(r"yarışmac|ben bilirim|ekran|görsel|dinle", t, re.I):
        return None, "program/görsel ifadesi içeriyor"
    tb = tr_buyuk(t)
    if any(len(k) >= 4 and k[:4] in tb for k in c.split()):
        return None, "cevabın kökü tanımda geçiyor"
    tur = 1 if n <= 8 else 2
    return {
        "kategori": "deyim" if re.search(r"deyim|tabir|söz", kategori or "", re.I) else "kelime",
        "tanim": t, "cevap": c,
        "harf_deseni": "+".join(str(len(k)) for k in c.split()),
        "harf_sayisi": n,
        "zorluk": "kolay" if n <= 6 else ("orta" if n <= 10 else "zor"),
        "puan": n * 10, "durum": "aday", "tur": tur, "kaynak": "benbilirim", "guven": guven,
    }, None


def kapsama_raporu(kayitlar):
    """Her tur için 24 harfin kaç farklı cevapla kapsandığını gösterir (pano tüm harfler için soru ister)."""
    for tur, (alt, ust) in TUR_ARALIK.items():
        cevaplar = {tr_buyuk(k["cevap"]) for k in kayitlar if alt <= len(k["cevap"].replace(" ", "")) <= ust}
        sayilar = {h: sum(h in c for c in cevaplar) for h in HARFIYEN_HARFLER}
        az = [h for h, s in sayilar.items() if s < 3]
        print(f"  Tur {tur} ({alt}-{ust} harf): {len(cevaplar)} soru | harf başına en az: "
              f"{min(sayilar.values())} | az olanlar (<3): {' '.join(az) or 'yok'}")


def harfiyen_aktar(havuz=None, dogrudan=False, sessiz=False):
    """Ben Bilirim sorularını Harfiyen havuz biçimine çevirir; varsayılan olarak havuz_aday.jsonl'a yazar."""
    yol = havuz_yolu(havuz)
    if not yol:
        if not sessiz:
            print("havuz.jsonl bulunamadı. --havuz D:\\...\\havuz.jsonl ile yolu ver (ya da SORU_HAVUZ ortam değişkeni).")
        return
    aday_yol = os.path.join(os.path.dirname(yol), "havuz_aday.jsonl")
    havuz_kayitlari = jsonl_oku(yol)
    gorulen = {norm(k["cevap"]) for k in havuz_kayitlari} | {norm(k["cevap"]) for k in jsonl_oku(aday_yol)}

    yeni, red = [], collections.Counter()
    con = db_ac()
    for soru, cevap, kat, guven in con.execute(
        "SELECT soru, cevap, kategori, guven FROM sorular WHERE guven != 'gorsel' ORDER BY id"
    ):
        kayit, neden = harfiyen_kaydi(soru, cevap, kat, guven)
        if not kayit:
            red[neden] += 1
        elif norm(kayit["cevap"]) in gorulen:
            red["havuzda zaten var (aynı cevap)"] += 1
        else:
            gorulen.add(norm(kayit["cevap"]))
            yeni.append(kayit)

    if dogrudan:  # yalnızca güveni yüksek olanlar doğrudan oyuna girer, şüphelileri adaya bırak
        dogru = [k for k in yeni if k["guven"] != "dusuk"]
        bekleyen = [k for k in yeni if k["guven"] == "dusuk"]
        if dogru:
            shutil.copy(yol, yol + ".bak")
            jsonl_yaz(yol, [{**{a: v for a, v in k.items() if a != "guven"}, "durum": "onaylandi"} for k in dogru])
        jsonl_yaz(aday_yol, bekleyen)
        print(f"Harfiyen: {len(dogru)} soru doğrudan havuza eklendi (yedek: havuz.jsonl.bak), {len(bekleyen)} şüpheli soru adaylara kaldı.")
        havuz_kayitlari += dogru
    else:
        jsonl_yaz(aday_yol, yeni)
        print(f"Harfiyen: {len(yeni)} yeni aday -> {aday_yol}")
        print("  İncelemek için: python bilirim.py harfiyen-onayla")
    if not sessiz or yeni:
        t1 = sum(k["tur"] == 1 for k in yeni)
        print(f"  Tur 1: {t1}, Tur 2: {len(yeni) - t1}")
        if red and not sessiz:
            print("  Uygun olmadığı için elenenler:")
            for neden, n in red.most_common():
                print(f"    {n:4}  {neden}")
        print("  Havuz kapsaması (onaylı + aday):")
        kapsama_raporu(havuz_kayitlari + jsonl_oku(aday_yol))


def harfiyen_onayla(havuz=None):
    """havuz_aday.jsonl'daki soruları tek tek onayla -> havuz.jsonl'a geçer."""
    yol = havuz_yolu(havuz)
    if not yol:
        sys.exit("havuz.jsonl bulunamadı. --havuz ile yolu ver.")
    aday_yol = os.path.join(os.path.dirname(yol), "havuz_aday.jsonl")
    adaylar = jsonl_oku(aday_yol)
    if not adaylar:
        print("Onay bekleyen aday yok.")
        return
    print(f"{len(adaylar)} aday var.  Enter = onayla,  d = düzelt,  r = reddet,  q = çık\n")
    onaylanan, kalan = [], []
    for i, k in enumerate(adaylar):
        print(f"[{i + 1}/{len(adaylar)}] Tur {k['tur']} · {k['harf_sayisi']} harf · {k['puan']} puan"
              + ("  ⚠ doğrulanmadı" if k.get("guven") == "dusuk" else ""))
        print(f"  Tanım: {k['tanim']}\n  Cevap: {k['cevap']}")
        girdi = input("  > ").strip().lower()
        if girdi == "q":
            kalan += adaylar[i:]
            break
        if girdi == "r":
            continue
        if girdi == "d":
            yeni_t = input("  Yeni tanım (boş = aynı): ").strip() or k["tanim"]
            yeni_c = input("  Yeni cevap (boş = aynı): ").strip() or k["cevap"]
            kayit, neden = harfiyen_kaydi(yeni_t, yeni_c, k["kategori"], "onayli")
            if not kayit:
                print(f"  Düzeltilen kayıt Harfiyen kurallarına uymuyor ({neden}), aday olarak kaldı.")
                kalan.append(k)
                continue
            k = kayit
        onaylanan.append({**{a: v for a, v in k.items() if a != "guven"}, "durum": "onaylandi"})
    if onaylanan:
        shutil.copy(yol, yol + ".bak")
        jsonl_yaz(yol, onaylanan)
    jsonl_yaz(aday_yol, kalan, ekle=False)
    print(f"\n{len(onaylanan)} soru havuza eklendi, {len(kalan)} aday beklemede.")


def hazirla(csv_yolu="sorular.csv", html_yolu="quiz.html", dogrudan=False):
    temizle_db()
    disa_aktar(csv_yolu)
    quiz_sayfasi(html_yolu)
    harfiyen_aktar(sessiz=True, dogrudan=dogrudan)  # havuz.jsonl bulunursa adayları da hazırlar (dogrudan: güvenliler havuza girer)


def otomatik(url, limit=None, dogrula_et=True, csv_yolu="sorular.csv", dogrudan=False):
    con = db_ac()
    videolar = playlist_videolari(url)
    if not videolar:
        sys.exit("Listede video bulunamadı. Bağlantının tam ve herkese açık olduğundan emin ol.")
    bitmis = {r[0] for r in con.execute("SELECT video_id FROM videolar WHERE islendi=1")}
    print(f"{len(videolar)} video bulundu, {len(bitmis & {v for v, _ in videolar})} tanesi daha önce işlenmiş.")

    basarisiz, denenen, art_arda_hata = [], 0, 0
    for vid, baslik in videolar:
        satir = con.execute("SELECT islendi FROM videolar WHERE video_id=?", (vid,)).fetchone()
        if satir and (satir[0] == 1 or (satir[0] == 2 and SAGLAYICI == "kural")):
            continue  # tamamlanmış (2 = noktalamasız altyazı: sadece kural modunda atlanır)
        if limit and denenen >= limit:
            break  # --limit: bu çalıştırmada en fazla N başarılı YENİ video işle
        print(f"- [{denenen + 1}] {baslik}")
        onbellekte = os.path.exists(os.path.join(CACHE_KLASORU, f"{vid}.txt"))
        try:
            metin = transkript_al(vid)
            art_arda_hata = 0
        except Exception as e:
            print(f"  transkript alınamadı: {e}")
            basarisiz.append((vid, baslik))
            art_arda_hata += 1
            if art_arda_hata >= 5:
                print("\n5 video üst üste başarısız: YouTube istekleri geçici engelliyor olabilir.")
                print("Biraz bekleyip komutu tekrar çalıştır, kaldığı yerden devam eder.")
                break
            continue
        denenen += 1
        print(f"  {metni_isle(con, vid, baslik, metin, dogrula_et)} yeni soru eklendi")
        if not onbellekte:
            time.sleep(1.5)  # YouTube'a nazik davran

    if basarisiz:
        print("\nTranskripti alınamayan videolar (elle kopyalayıp 'dosya' komutuyla işleyebilirsin):")
        for vid, baslik in basarisiz:
            print(f"  https://www.youtube.com/watch?v={vid}  {baslik}")
    hazirla(csv_yolu, dogrudan=dogrudan)


def dosya(yol, baslik=None, dogrudan=False):
    con = db_ac()
    with open(yol, encoding="utf-8") as f:
        metin = f.read()
    vid = "dosya_" + re.sub(r"\W+", "_", os.path.basename(yol))
    n = metni_isle(con, vid, baslik or os.path.basename(yol), metin)
    print(f"{n} yeni soru eklendi.")
    hazirla(dogrudan=dogrudan)


# ------------------------------------------------------------------ kullanım komutları
def sor(adet, kategori=None):
    con = db_ac()
    sql, arg = "SELECT soru, cevap, kategori, guven FROM sorular", ()
    if kategori:
        sql, arg = sql + " WHERE kategori LIKE ?", (f"%{kategori}%",)
    satirlar = con.execute(sql, arg).fetchall()
    if not satirlar:
        sys.exit("Soru bulunamadı. Önce 'otomatik' veya 'dosya' komutunu çalıştır.")
    secilen = random.sample(satirlar, min(adet, len(satirlar)))
    dogru = 0
    for n, (soru, cevap, kat, guven) in enumerate(secilen, 1):
        print(f"\n[{n}/{len(secilen)}] ({kat}) {soru}")
        input("  Cevabını düşün, Enter'a bas...")
        print(f"  Cevap: {cevap}" + ("   (⚠ doğrulanmadı)" if guven == "dusuk" else ""))
        if input("  Bildin mi? (e/h): ").strip().lower() == "e":
            dogru += 1
    print(f"\nSonuç: {dogru}/{len(secilen)}")


def ara(kelime):
    con = db_ac()
    k = f"%{kelime}%"
    for soru, cevap, kat in con.execute(
        "SELECT soru, cevap, kategori FROM sorular WHERE soru LIKE ? OR cevap LIKE ?", (k, k)
    ):
        print(f"({kat}) {soru}\n   -> {cevap}\n")


def istatistik():
    con = db_ac()
    v = con.execute("SELECT COUNT(*), SUM(islendi) FROM videolar").fetchone()
    print(f"Videolar: {v[0]} (tamamlanan: {v[1] or 0})")
    print(f"Toplam soru: {con.execute('SELECT COUNT(*) FROM sorular').fetchone()[0]}")
    supheli = con.execute("SELECT COUNT(*) FROM sorular WHERE guven = 'dusuk'").fetchone()[0]
    print(f"Doğrulanamayan (⚠): {supheli}")
    for kat, n in con.execute("SELECT kategori, COUNT(*) FROM sorular GROUP BY kategori ORDER BY 2 DESC"):
        print(f"  {kat}: {n}")


def main():
    p = argparse.ArgumentParser(description="Ben Bilirim otomatik soru çıkarıcı")
    alt = p.add_subparsers(dest="komut", required=True)

    a = alt.add_parser("otomatik", help="liste -> transkript -> sorular -> CSV")
    a.add_argument("url")
    a.add_argument("--limit", type=int)
    a.add_argument("--dogrulama-yok", action="store_true", help="ikinci doğrulama çağrısını atla (Ollama modunda zaten kapalı)")
    a.add_argument("--csv", default="sorular.csv")
    a.add_argument("--havuza-ekle", action="store_true", help="güveni yüksek soruları onaysız doğrudan havuz.jsonl'a ekle (şüpheliler adayda kalır)")

    d = alt.add_parser("dosya", help="elle kopyalanmış transkript dosyasını işle")
    d.add_argument("yol")
    d.add_argument("--baslik")
    d.add_argument("--havuza-ekle", action="store_true", help="güveni yüksek soruları doğrudan havuz.jsonl'a ekle")

    c = alt.add_parser("disa-aktar")
    c.add_argument("yol", nargs="?", default="sorular.csv")

    s = alt.add_parser("sor")
    s.add_argument("adet", type=int, nargs="?", default=5)
    s.add_argument("--kategori")

    r = alt.add_parser("ara")
    r.add_argument("kelime")

    alt.add_parser("istatistik")
    alt.add_parser("incele", help="⚠ şüpheli soruları tek tek onayla/düzelt/sil")
    alt.add_parser("hazirla", help="temizlik + sorular.csv + quiz.html + Harfiyen adayları (otomatik komutu bunu kendisi çalıştırır)")
    ha = alt.add_parser("harfiyen-aktar", help="soruları Harfiyen havuz biçimine çevir -> havuz_aday.jsonl")
    ha.add_argument("--havuz", help="havuz.jsonl yolu (verilmezse otomatik aranır)")
    ha.add_argument("--dogrudan", action="store_true", help="güveni yüksek soruları onaysız doğrudan havuza ekle")
    ho = alt.add_parser("harfiyen-onayla", help="adayları tek tek onayla -> havuz.jsonl")
    ho.add_argument("--havuz")

    arg = p.parse_args()
    if arg.komut == "otomatik":
        otomatik(arg.url, arg.limit, not arg.dogrulama_yok, arg.csv, arg.havuza_ekle)
    elif arg.komut == "dosya":
        dosya(arg.yol, arg.baslik, arg.havuza_ekle)
    elif arg.komut == "disa-aktar":
        disa_aktar(arg.yol)
    elif arg.komut == "sor":
        sor(arg.adet, arg.kategori)
    elif arg.komut == "ara":
        ara(arg.kelime)
    elif arg.komut == "istatistik":
        istatistik()
    elif arg.komut == "incele":
        incele()
    elif arg.komut == "hazirla":
        hazirla()
    elif arg.komut == "harfiyen-aktar":
        harfiyen_aktar(arg.havuz, arg.dogrudan)
    elif arg.komut == "harfiyen-onayla":
        harfiyen_onayla(arg.havuz)


if __name__ == "__main__":
    main()
