#!/usr/bin/env python3
"""
Ben Bilirim: oynatma listesinden otomatik soru-cevap çıkarıcı (v2)

Kurulum (varsayılan mod ücretsiz, yapay zeka ve API anahtarı gerektirmez):
    pip install yt-dlp youtube-transcript-api "psycopg[binary]"
    Veritabanı Supabase'dedir: depo kökündeki .env dosyasına HARFIYEN_DATABASE_URL=postgresql://... ekle
    (tablolar: harfiyen_bilirim_videolar, harfiyen_bilirim_sorular, harfiyen_sorular).

Tek komutla tüm süreç (liste -> transkript -> kurallarla soru çıkarma -> CSV):
    python bilirim.py otomatik "https://www.youtube.com/playlist?list=PLFHwze3b-3Ls" --limit 5
    (--limit: bu çalıştırmada en fazla N YENİ video. Her çalıştırma listede kaldığı yerden devam eder.)

Çıkarma modu (BILIRIM_SAGLAYICI ortam değişkeni):
    kural      varsayılan; ücretsiz, hızlı, kural tabanlı
    ollama     yerel yapay zeka modeli (ücretsiz, güçlü bilgisayar ister)
    anthropic  Claude API (ücretli, en doğru; pip install anthropic + ANTHROPIC_API_KEY)

Yeni sorular onay beklemeden oyuna girer; önce otomatik kontrolden geçer. Elenenler nedeniyle
birlikte elenenler.csv dosyasına yazılır. duzeltilenler.csv'de elle düzeltilmiş hali bulunan soruların
yerine o hali eklenir. Kontrol türü (BILIRIM_KONTROL, ortam değişkeni ya da .env satırı):
    sozluk     varsayılan; ücretsiz. Cevabı ve anlamını TDK sözlüğünden (tdk_sozluk.json.gz) doğrular, yazım
               hatalarını düzeltir. Doğrulayamadığı sorular da eklenir, dogrulanmayanlar.csv'de listelenir
    claude     sözlüğün doğrulayamadıklarını ayrıca Claude'a kontrol ettirir, uymayanı eler (ücretli;
               pip install anthropic + .env dosyasına ANTHROPIC_API_KEY=...)
    ollama     aynısını yerel modele yaptırır (ücretsiz, Türkçede daha çok yanılır)

Diğer komutlar:
    python bilirim.py harfiyen-aktar                            # eldeki soruları kontrol edip oyuna ekle
    python bilirim.py sunucu-temizle                            # oyundaki sunucu konuşmasını ve bilinen cevap hatalarını düzelt
    python bilirim.py dosya transkript.txt --baslik "Bölüm 1"   # elle kopyalanmış transkript
    python bilirim.py topla --limit 3                           # YENİ videolardan soru topla, oyuna EKLEME (youtube_sorular.csv)
    python bilirim.py parolla --dene                            # Parolla'dan az sayıda soru çek, yalnızca CSV'ye yaz
    python bilirim.py parolla                                   # Parolla'dan soru çek, kontrol et, oyuna ekle
    python bilirim.py disa-aktar sorular.csv                    # tüm soruları CSV yap
    python bilirim.py sor 5 --kategori Tarih                    # quiz modu
    python bilirim.py ara "osmanlı"
    python bilirim.py istatistik
"""
import argparse
import collections
import csv
import difflib
import functools
import glob
import gzip
import json
import math
import os
import random
import re
import sys
import tempfile
import time
import urllib.request


# Supabase bağlantısı depo kökündeki harfiyen_db.py'den gelir (HARFIYEN_DATABASE_URL).
def _harfiyen_db_yukle():
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(5):
        if os.path.exists(os.path.join(d, "harfiyen_db.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            import harfiyen_db
            return harfiyen_db
        d = os.path.dirname(d)
    sys.exit("harfiyen_db.py bulunamadı (Harfiyen depo kökünde olmalı).")


hdb = _harfiyen_db_yukle()
VIDEOLAR = hdb.BILIRIM_VIDEOLAR   # harfiyen_bilirim_videolar
SORULAR = hdb.BILIRIM_SORULAR     # harfiyen_bilirim_sorular
HAVUZ = hdb.SORULAR               # harfiyen_sorular (oyunun soru havuzu)
CACHE_KLASORU = "transkriptler"
KONTROL = (os.environ.get("BILIRIM_KONTROL") or hdb._env_dosyasindan("BILIRIM_KONTROL") or "sozluk").strip().lower()
KONTROL_ONBELLEK = "kontrol_sonuclari.json"   # aynı soru için ikinci kez ücret ödenmesin
ELENENLER_CSV = "elenenler.csv"
DOGRULANMAYANLAR_CSV = "dogrulanmayanlar.csv"
DUZELTILENLER_CSV = "duzeltilenler.csv"
SUNUCU_YEDEK_CSV = "sunucu_temizlenenler.csv"
SOZLUK_DOSYASI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tdk_sozluk.json.gz")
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
    """Supabase'e bağlanır. Tablolar supabase/migrations içindeki migration ile oluşturulur."""
    return hdb.baglan()


def soru_ekle(con, video_id, s):
    """Soruyu kaydeder; yeni eklendiyse id döner, tekrarsa None."""
    soru, cevap = s["soru"].strip(), s["cevap"].strip()
    try:
        puan = int(s.get("puan")) if s.get("puan") not in (None, "") else None
    except (TypeError, ValueError):
        puan = None
    guven = "dusuk" if s.get("guven") == "dusuk" else "yuksek"
    satir = con.execute(
        f"INSERT INTO {SORULAR}(video_id, soru, cevap, kategori, puan, guven, soru_norm) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (soru_norm) DO NOTHING RETURNING id",
        (video_id, soru, cevap, s.get("kategori") or "Diğer", puan, guven, norm(soru)),
    ).fetchone()
    return satir[0] if satir else None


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


class YoutubeEngeli(Exception):
    """YouTube istekleri engelliyor ya da robot doğrulaması istiyor."""


ENGEL_RE = re.compile(r"IpBlocked|RequestBlocked|TooManyRequests|HTTP Error 429|not a bot|captcha", re.I)


def transkript_al(video_id, engelde_dur=False):
    """engelde_dur=True: YouTube engelinde yedek yolu denemez, YoutubeEngeli fırlatır."""
    os.makedirs(CACHE_KLASORU, exist_ok=True)
    yol = os.path.join(CACHE_KLASORU, f"{video_id}.txt")
    if os.path.exists(yol):
        with open(yol, encoding="utf-8") as f:
            return f.read()
    try:
        metin = _api_transkript(video_id)
    except Exception as e1:
        if engelde_dur and ENGEL_RE.search(f"{type(e1).__name__} {e1}"):
            raise YoutubeEngeli(type(e1).__name__) from e1
        try:
            metin = _ytdlp_transkript(video_id)
        except Exception as e2:
            if engelde_dur and ENGEL_RE.search(str(e2)):
                raise YoutubeEngeli(str(e2).strip()[:150]) from e2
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


def _anthropic(prompt, max_tokens, sema=None):
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY")
                                      or hdb._env_dosyasindan("ANTHROPIC_API_KEY"))
    ek = {"output_config": {"format": {"type": "json_schema", "schema": sema}}} if sema else {}
    r = _client.messages.create(
        model=MODEL, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}], **ek
    )
    if r.stop_reason != "end_turn":
        raise RuntimeError(f"Claude yanıtı tamamlanmadı: {r.stop_reason}")
    return next(b.text for b in reversed(r.content) if b.type == "text")  # ilk blok düşünme bloğu olabilir


def llm(prompt, max_tokens=16000):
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
            f"SELECT id, soru, cevap FROM {SORULAR} WHERE id = ANY(%s)", (list(grup),)
        ).fetchall()
        liste = "\n".join(f"{r[0]} | {r[1]} | {r[2]}" for r in satirlar)
        for k in json_ayikla(llm(DOGRULAMA_PROMPTU.replace("__LISTE__", liste))):
            if not isinstance(k, dict) or "id" not in k:
                continue
            if k.get("durum") == "duzelt" and k.get("cevap"):
                con.execute(f"UPDATE {SORULAR} SET cevap=%s WHERE id=%s", (k["cevap"].strip(), k["id"]))
            elif k.get("durum") == "supheli":
                con.execute(f"UPDATE {SORULAR} SET guven='dusuk' WHERE id=%s", (k["id"],))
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


# ------------------------------------------------ Kelime Oyunu (tv2) için kural tabanlı ayrıştırıcı
# Programın akışı:  "Beş harflilerdeyiz. Arapça kökenli tek kelime görelim." -> TANIM -> ">>" yarışmacı konuşur, harf alır
#                   -> sunucu cevabı tekrarlar: "Beyan. Doğru cevap."  (bilinemezse: "Kıyafet olacaktı")
# Her yarışmacıya 14 soru sorulur: 4'ten 10 harfliye kadar her uzunluktan ikişer tane. Cevabın harf sayısı bu sıraya
# uymuyorsa altyazı cevabı yanlış yazmış olabilir: guven='dusuk'.
KO_CEVAP_RE = re.compile(r"\bdo[ğg]ru[.,]?\s+cevap\b|\bolacakt[ıi]\b", re.I)
KO_YARISMACI_RE = re.compile(r"\bilk (?:kelime|soru)\w*(?: \w+)? gel(?:iyor|ir|sin)\b", re.I)
KO_IPUCU_RE = re.compile(  # tanımdan hemen önceki sunucu sözü
    r"\b(?:görelim|gelsin|buyursunlar|bakalım|bakayım|geliyor|gönder|soruyoruz|nasılmış|neymiş|soracağız|isteyeceğiz|istiyoruz)\b", re.I)
KO_DUYURU_RE = re.compile(
    r"harfl[ie]|harfliyiz|kökenli(?:yiz|ymiş)?(?: \w+){0,3}$|\b(?:tek|iki|birleşik)(?: bir)? kelime|mastarla bitiyor|istediğimiz cevap|"
    r"\b(?:ihtiyacımız|efendim|saniye\w*|sürem?iz|sorumuz|harfimiz)\b", re.I)
KO_SOHBET_RE = re.compile(  # tanım isimle ya da mastarla biter; çekimli fiille ve hitapla biten cümle sohbettir
    r"\b(?:Bey|Hanım)\b|yerden geldi|\b(?:yani|ya|gibi|bu|var|yok|işte|değil|mi|mı|mu|mü|olur|olacak|bilirsiniz)$|"
    r"(?:[ıiuü]yor(?:um|uz|sunuz|lar|muş)?|(?:y?[ae]ca[kğ]|y?ece[kğ])(?:ım|im|ız|iz|lar|ler|sınız|siniz)|"
    r"[sş][ıiuü]n[ıiuü]z|[ıiuü]yoruz|d[ıiuü]k|d[ıiuü]m|t[ıiuü]k|t[ıiuü]m|el[iı]m|al[ıi]m)$", re.I)
KO_SAYILAR = {"dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10}
KO_SIRA_RE = re.compile(r"harf(?:l[ie]|iler)|\bson soru", re.I)   # yeni sorunun duyurusu
KO_HARFLI_RE = re.compile(r"\b(dört|beş|altı|yedi|sekiz|dokuz|on|10|[4-9])\w{0,2}\.?\s+harf(?:l[ie]|iler)", re.I)
KO_YARIM_RE = re.compile(r"\b(?:kullanılan|gelen|olan|verilen|bulunan|yapılan|eden|bir|ve|veya|ya da|için|ile|gibi|en)$", re.I)


def _ko_cumleler(metin):
    """[(cümle, konuşmacı bu cümleyle mi değişti)]"""
    sonuc = []
    for sira in metin.split(">>"):
        for i, c in enumerate(c for c in BOL_RE.split(sira.strip()) if c.strip(" .,")):
            sonuc.append((c.strip(), i == 0))
    return sonuc


def _ko_soru(cumleler):
    """Duyurudan sonraki ilk tanım cümlesi: (soru, duyuru metni, kesin mi) ya da None."""
    bas = max([i for i, (c, _) in enumerate(cumleler) if KO_SIRA_RE.search(c)] or [0])
    ipucu = next((i for i in range(bas, len(cumleler)) if KO_IPUCU_RE.search(cumleler[i][0])), None)
    if ipucu is None:
        return None
    for i in range(ipucu + 1, len(cumleler)):
        tam = cumleler[i][0]
        c = re.split(r"\s+(?:e+|ı+|h?ı*m+)\b[\s,.]*", tam, maxsplit=1)[0]  # "... üzüntü duyan kimse eee pişman ama e harf alayım"
        if re.search(r"\bharf(?:i|ler)? (?:al[ıa]|ver|rica)", c, re.I) or i > ipucu + 8:
            return None  # yarışmacı harf almaya başlamış, tanım kaçmış
        if KO_IPUCU_RE.search(c) and len(c.split()) < 12:
            ipucu = i
            continue
        if c.endswith("?") or len(c.split()) < 4 or (KO_DUYURU_RE.search(c) and len(c.split()) < 8) or KO_SOHBET_RE.search(c.rstrip(" .,!")):
            continue
        kesin = c == tam and tam[-1] in ".!"  # noktasız biten tanımın sınırı belirsizdir
        c = re.sub(r"(?<=m[ae]k)\s+süre[.!]?$", "", c)  # tanıma yapışan "Süre!" uyarısı
        if KO_YARIM_RE.search(c.rstrip(" ,")) and i + 1 < len(cumleler):  # tanımın sonu öbür konuşmacıya yazılmış
            c, kesin = f"{c} {cumleler[i + 1][0]}", False
        son = c.rstrip(" .,!").split()[-1]
        if son[:1].isupper():
            kesin = False  # yarışmacının ilk tahmini tanıma yapışmış olabilir: "... tarım emekçisi Rençper."
        soru = _soru_duzelt([c.rstrip(" ,")])
        return (soru, " ".join(x for x, _ in cumleler[bas:i]), kesin) if len(soru) >= 15 else None
    return None


def _ko_uzunluk(cevap):
    return len(re.sub(r"[^\w]", "", cevap))


def kelimeoyunu_cikar(metin):
    """Kelime Oyunu transkriptinden [{soru, cevap, kategori, puan, guven}] çıkarır. Noktalama ve ">>" işareti ister."""
    metin = re.sub(r"\s+", " ", ETIKET_RE.sub("", metin).replace("&gt;", ">"))
    if metin.count(">>") < 50:
        return []
    sonuc = []
    for bolum in KO_YARISMACI_RE.split(metin)[1:]:
        adaylar, son = [], 0
        for m in KO_CEVAP_RE.finditer(bolum):
            cumleler = _ko_cumleler(bolum[son : m.start()])
            bulunan = _ko_soru([("ilk kelime geliyor", True)] + cumleler if not adaylar and not son else cumleler)
            bilindi = not m.group().lower().startswith("olacak")
            if not bulunan:
                if bilindi:  # tanımı ayrıştırılamadı ama sırada yer tutar
                    adaylar.append(None)
                    son = m.end()
                continue
            son = m.end()
            adaylar.append((*bulunan, [re.sub(r"^(?:e+|evet)[\s,.]+", "", c, flags=re.I).strip(" .,;:!?") for c, _ in cumleler[-5:]], bilindi))
        n = len(adaylar)
        for k, aday in enumerate(adaylar):
            if not aday:
                continue
            soru, duyuru, kesin, sozler, bilindi = aday
            uzunluklar = {4 + s // 2 for s in range(k, max(k, 13 - (n - 1 - k)) + 1)}
            d = KO_HARFLI_RE.search(duyuru)
            if d:
                uzunluklar &= {KO_SAYILAR.get(d.group(1).lower()) or int(d.group(1))}
            cevap = sozler[-1]
            if _ko_uzunluk(cevap) not in uzunluklar:  # "Ana yurt >> anayt": harf sayısı tutan yakın söyleyişi al
                cevap = next((c for c in reversed(sozler[:-1]) if _ko_uzunluk(c) in uzunluklar
                              and difflib.SequenceMatcher(None, norm(c), norm(cevap)).ratio() >= 0.7), cevap)
            if re.search(r"birleşik", duyuru, re.I):
                cevap = cevap.replace(" ", "")
            elif re.search(r"tek kelime", duyuru, re.I) and " " in cevap:
                kesin = False
            if not cevap or len(cevap.split()) > 3 or len(norm(cevap)) < 3:
                continue
            uygun = _ko_uzunluk(cevap) in uzunluklar and len(uzunluklar) <= 2
            if not bilindi and not uygun:
                continue
            kategori = next((ad for ad, kalip in KATEGORILER if re.search(kalip, duyuru, re.I)), "Diğer")
            sonuc.append({"soru": soru, "cevap": cevap[:1].replace("i", "İ").upper() + cevap[1:], "kategori": kategori, "puan": None,
                          "guven": "yuksek" if kesin and uygun and bilindi else "dusuk"})
    return sonuc


# ---------------------------------------------------------------------- iş akışı
def metni_isle(con, video_id, baslik, metin, dogrula_et=True):
    """Bir transkriptten soruları çıkarıp kaydeder. Eklenen soru sayısını döndürür."""
    con.execute(f"INSERT INTO {VIDEOLAR}(video_id, baslik) VALUES (%s,%s) ON CONFLICT (video_id) DO NOTHING",
                (video_id, baslik))
    yeni, hata = [], False
    # kural/ollama modunda ikinci doğrulama yok; claude kontrolü açıksa aynı işe iki kez ücret ödenmesin
    dogrula_et = dogrula_et and SAGLAYICI == "anthropic" and KONTROL != "claude"
    if SAGLAYICI == "kural" and not noktalamali_mi(metin):
        print("  noktalamasız otomatik altyazı: kural modu bunda güvenilir değil, atlandı "
              "(BILIRIM_SAGLAYICI=ollama veya anthropic ile işlenebilir)")
        con.execute(f"UPDATE {VIDEOLAR} SET islendi=2 WHERE video_id=%s", (video_id,))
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
        con.execute(f"UPDATE {VIDEOLAR} SET islendi=1 WHERE video_id=%s", (video_id,))
        con.commit()
    return len(yeni)


def disa_aktar(yol):
    con = db_ac()
    satirlar = con.execute(
        "SELECT v.baslik, s.kategori, s.puan, s.soru, s.cevap, s.guven "
        f"FROM {SORULAR} s LEFT JOIN {VIDEOLAR} v USING(video_id) ORDER BY s.id"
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
    for sid, soru, cevap, guven in con.execute(f"SELECT id, soru, cevap, guven FROM {SORULAR}").fetchall():
        soru_t, cevap_t = soru.replace(">>", " "), cevap.replace(">>", " ")  # eski kayıtlardaki konuşmacı işareti
        s = tr_ilk_buyuk(re.sub(r"\s+", " ", soru_t).strip())
        c = tr_ilk_buyuk(re.sub(r"\s+", " ", cevap_t).strip(" .,;:"))
        if not c or len(s) < 20 or len(s) > 400 or len(c) > 60:
            con.execute(f"DELETE FROM {SORULAR} WHERE id=%s", (sid,))
            sil += 1
            continue
        if (s, c) != (soru, cevap):
            con.execute(f"UPDATE {SORULAR} SET soru=%s, cevap=%s WHERE id=%s", (s, c, sid))
            duzeltilen += 1
        if GORSEL_RE.search(s) and guven != "onayli":
            con.execute(f"UPDATE {SORULAR} SET guven='gorsel' WHERE id=%s", (sid,))
            gorsel += 1
    con.commit()
    print(f"Temizlik: {duzeltilen} düzeltildi, {sil} bozuk kayıt silindi, {gorsel} görsel/sesli soru dışarıda bırakıldı.")


def incele():
    """⚠ işaretli (şüpheli) soruları tek tek gözden geçirip onayla / düzelt / sil."""
    con = db_ac()
    liste = con.execute(f"SELECT id, soru, cevap, kategori FROM {SORULAR} WHERE guven='dusuk' ORDER BY id").fetchall()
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
            con.execute(f"DELETE FROM {SORULAR} WHERE id=%s", (sid,))
        else:
            if k == "d":
                yeni_s = input("  Yeni soru (boş = aynı): ").strip() or soru
                yeni_c = input("  Yeni cevap (boş = aynı): ").strip() or cevap
                con.execute(f"UPDATE {SORULAR} SET soru=%s, cevap=%s WHERE id=%s", (yeni_s, yeni_c, sid))
            con.execute(f"UPDATE {SORULAR} SET guven='onayli' WHERE id=%s", (sid,))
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
            f"SELECT soru, cevap, kategori, puan, guven FROM {SORULAR} WHERE guven IN ('yuksek','onayli','dusuk') ORDER BY id"
        )
    ]
    js = json.dumps(veri, ensure_ascii=False).replace("</", "<\\/")
    with open(yol, "w", encoding="utf-8") as f:
        f.write(QUIZ_HTML.replace("__VERI__", js))
    print(f"Quiz sayfası hazır ({len(veri)} soru): {yol}  (çift tıklayıp tarayıcıda açabilirsin)")


# ------------------------------------------------------------ Harfiyen soru havuzu entegrasyonu
# Harfiyen: 24 harflik pano. Her kutunun cevabında o harf geçer. Tur 1: en çok 8 harf,
# tur 2: 9 ve daha çok harf (üst sınır yok). Puan = harf sayısı x 10 (QuestionBank.cs hesaplar).
# Havuz Supabase'deki harfiyen_sorular tablosundadır. Oyun yalnızca durum='onaylandi' olanları yükler;
# otomatik çıkarılan sorular kontrol_et'ten geçerse doğrudan 'onaylandi' olarak yazılır, onay beklemez.
HARFIYEN_HARFLER = list("ABCÇDEFGHİKLMNOPRSŞTUÜYZ")
HARF_KUMESI = set("ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ ")
PAROLLA_URL = "https://strapi.parolla.app/api/modes/unlimited"   # her istekte harf başına rastgele bir soru döner
PAROLLA_ID = "parolla"    # harfiyen_bilirim_sorular.video_id ve harfiyen_sorular.kaynak değeri
PAROLLA_ONIZLEME_CSV = "parolla_onizleme.csv"
TUR_ARALIK = {1: (1, 8), 2: (9, 999)}


def tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


# Sunucunun sorudan önce söylediği, soruya ait olmayan sözler ("Şu soru:", "Yasin Bey, sizin için efendim." ...).
# Baştan itibaren, hiçbiri uymayana kadar sırayla silinir.
_KISI = r"[A-ZÇĞİÖŞÜ]\w+(?: [A-ZÇĞİÖŞÜ]\w+)? (?:[Bb]ey|[Hh]anım)"
_SORU = r"(?i:(?:(?:şu|sıradaki|ilk|turun son)\s+)?soru(?:muz|su|yu|sa)?(?:y*sa)?)"
_SON = r"(?i:\s+[şs]öyle)?(?i:\s+efendim)?"
SUNUCU_SOZLERI = [re.compile(k) for k in (
    rf"^{_SORU}{_SON}\s*[.:,]\s*",                                    # "Şu soru:", "Sorumuzsa şöyle efendim."
    r"^(?i:şu soru(?:muz)?|sıradaki soru(?:muz)?)\s+",                # noktalamasız: "Şu sorumuz aklı kabul ..."
    r"^(?i:(?:ise |da )?şöyle)(?i:\s+efendim)?\s*[.:,]\s*",           # başı kesilmiş "(Sorumuz) ise şöyle efendim."
    rf"^.{{0,110}}?\b(?i:sorumuz(?:sa)?){_SON}\s*[.:]\s+",            # "Eylem Hanım için sorumuz şöyle efendim."
    rf"^{_KISI}(?:,?\s+(?i:sizin için|için)|['’]?(?:[ea]|l[ea])\b(?:\s+d[ea]\b)?)(?:\s+{_SORU})?{_SON}\s*[.:,]?\s+",
    rf"^{_KISI}\.\s+",                                                # "Yasin Bey. Bir şey yapmaktan ..."
    r"^(?i:sizin için)(?i:\s+efendim)?\s*[.:,]\s+",
    r"^(?i:bu kez)\s+",
    r"^(?i:hıhım|inşallah|haydi bakalım|tamam|evet|peki)(?i:\s+efendim)?\.\s+",
    # Kategori geçişleri: "Coğrafyayla başlıyoruz.", "Birlikte bir söz arıyoruz.", "Dizilerden alacağımız soru."
    r"^[^.!?:\"]{0,50}(?i:l[ea] başlıyoruz|l[ea] devam ed(?:eceğiz|iyoruz)|kültürle yapıyoruz|bir söz arıyoruz|bilgisi daha gelir"
    r"|çıkacak karşımıza|daha karşımıza çıkar|filmlerden giriyor|geri aldık|(?:belirleyecek|alacağımız|gereçlerden şu) soru)"
    r"[^.!?:\"]{0,30}\.\s+",
)]
# Soru değil, sunucunun soruyla ilgili açıklaması: "Bu soruda iki cevabı da kabul ederiz"
SORU_DEGIL_RE = re.compile(r"\bkabul (?:ederiz|ediyoruz|edeceğiz)\W*$", re.I)


def sunucu_sozunu_sil(soru):
    """Sorunun başındaki sunucu konuşmasını siler; kalan kısım soru olamayacak kadar kısaysa dokunmaz."""
    t, onceki = soru.strip(), None
    while t != onceki:
        onceki = t
        for kalip in SUNUCU_SOZLERI:
            t = kalip.sub("", t, count=1)
    if t == soru.strip() or len(t) < 20:
        return soru
    if t.count('"') == 1:  # silinen kısımda kalan ya da altyazıda hiç kapanmamış tırnak
        t = t[1:] if t[0] == '"' else '"' + t
    return tr_ilk_buyuk(t)


# Altyazının yanlış yazdığı cevaplar (norm() hali) -> doğrusu
CEVAP_DUZELTME = {"montre boğazlar": "Montrö Boğazlar", "yeni yenihan": "Yenihan", "akçe karagün": "Ak akçe kara gün",
                  "karola": "Karyola", "aman aman": "Amman", "kontr kontr": "Kontrpiye",
                  "tüo vermek": "Tüyo vermek", "yağ nasip": "Ya nasip", "kası çizmesi": "Kasık çizmesi",
                  "pedy": "Ayaklı ansiklopedi"}
# Bu sorularda cevap gerçekten iki kez aynı kelime olabilir (şarkı, dizi adı gibi), tekrar silinmez
TEKRARLI_AD_RE = re.compile(r"şarkı|türkü|albüm|beste|eser|film|dizi|roman|kitap|şiir|oyun|ikileme", re.I)


@functools.lru_cache(maxsize=1)
def _sozluk_basliklari():
    if not os.path.exists(SOZLUK_DOSYASI):
        return frozenset()
    with gzip.open(SOZLUK_DOSYASI, "rt", encoding="utf-8") as f:
        return frozenset(sozluk_anahtari(b) for b, _ in json.load(f))


def cevap_duzelt(soru, cevap):
    """Bilinen altyazı hatalarını düzeltir; sunucunun iki kez söylediği cevabı teke indirir: "Korno korno" -> "Korno".
    "yavaş yavaş" gibi sözlükte ikileme olarak bulunanlara dokunmaz."""
    cevap = CEVAP_DUZELTME.get(norm(cevap), cevap)
    k = cevap.split()
    if len(k) == 2 and norm(k[0]) == norm(k[1]) and not TEKRARLI_AD_RE.search(soru):
        basliklar = _sozluk_basliklari()
        if sozluk_anahtari(k[0]) in basliklar and sozluk_anahtari(cevap) not in basliklar:
            return k[0]
    return cevap


def bosluk_duzelt(soru, cevap):
    """Boşluk doldurma sorusunda baştaki sunucu sözünü siler, cevapta yalnızca boşluğa gelen kısmı bırakır:
    "... noktası" + "Direnek noktası" -> "Direnek"."""
    soru = tr_ilk_buyuk(sunucu_sozunu_sil(soru).strip())
    if soru.count("...") != 1:
        return soru, cevap
    once, sonra = soru.split("...")
    once = norm(re.split(r"[.!?:]\s", once)[-1]).split()
    sonra = norm(sonra).split()
    k = cevap.split()

    def ayni(a, b):  # "üstü" / "üstüne" gibi ek farklarını da aynı say
        a, b = norm(a), norm(b)
        return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))

    if sonra and len(k) > len(sonra) and all(map(ayni, k[-len(sonra):], sonra)):
        k = k[:-len(sonra)]
    if once and len(k) > len(once) and all(map(ayni, k, once)):
        k = k[len(once):]
    yari = len(k) // 2
    if yari and norm(" ".join(k[:yari])) == norm(" ".join(k[yari:])):  # sunucu cevabı iki kez söylemiş
        k = k[:yari]
    return soru, cevap_duzelt(soru, " ".join(k))


def harf_bilgisi(c):
    """Cevabın harf sayısından türeyen havuz alanları."""
    n = len(c.replace(" ", ""))
    return {
        "harf_deseni": "+".join(str(len(k)) for k in c.split()),
        "harf_sayisi": n,
        "zorluk": "kolay" if n <= 6 else ("orta" if n <= 10 else "zor"),
        "puan": n * 10, "tur": 1 if n <= 8 else 2,
    }


def harfiyen_kaydi(soru, cevap, kategori="", guven="yuksek", kaynak="benbilirim"):
    """Ham soruyu Harfiyen havuz kaydına çevirir. (kayıt, None) ya da (None, red nedeni)."""
    soru = sunucu_sozunu_sil(soru)
    if SORU_DEGIL_RE.search(soru):
        return None, "soru değil, sunucu açıklaması"
    if "..." in soru:
        soru, cevap = bosluk_duzelt(soru, cevap)
    cevap = cevap_duzelt(soru, cevap)
    c = re.sub(r"\s+", " ", tr_buyuk(cevap)).strip(" .,;:!?\"'’")
    if not c or any(ch not in HARF_KUMESI for ch in c):
        return None, "cevapta rakam/özel karakter var"
    t = re.sub(r"\s+", " ", soru).strip()
    if not t.endswith("..."):  # sondaki "..." doldurulacak boşluktur, korunur
        t = t.rstrip(".")
    if "?" in t:
        return None, "soru işareti içeriyor"
    # Boşluk doldurmada "Tanım. ... Nehri" biçimi tek soru sayılır: boşluklu son parça cümle sayımına girmez
    govde = re.sub(r"[.!]\s+[^.!]*\.\.\.[^.!]*$", "", t).replace("...", "_")
    if "..." in t:
        govde = re.sub(r"(\d)\.(?=\s[a-zçğıöşü])", r"\1", govde)  # "15. yüzyılda": sıra sayısı cümle sonu değildir
    if re.search(r"[.!]\s", govde):
        return None, "birden fazla cümle"
    if not 20 <= len(t) <= 170:
        return None, "tanım çok kısa/uzun"
    if re.search(r"yarışmac|ben bilirim|ekran|görsel|dinle", t, re.I):
        return None, "program/görsel ifadesi içeriyor"
    tb = tr_buyuk(t)
    if any(len(k) >= 4 and k[:4] in tb for k in c.split()):
        return None, "cevabın kökü tanımda geçiyor"
    return {
        "kategori": "deyim" if re.search(r"deyim|tabir|söz", kategori or "", re.I) else "kelime",
        "tanim": t, "cevap": c, **harf_bilgisi(c),
        "durum": "aday", "kaynak": kaynak, "guven": guven,
    }, None


def kapsama_raporu(kayitlar):
    """Her tur için 24 harfin kaç farklı cevapla kapsandığını gösterir (pano tüm harfler için soru ister)."""
    for tur, (alt, ust) in TUR_ARALIK.items():
        cevaplar = {tr_buyuk(k["cevap"]) for k in kayitlar if alt <= len(k["cevap"].replace(" ", "")) <= ust}
        sayilar = {h: sum(h in c for c in cevaplar) for h in HARFIYEN_HARFLER}
        az = [h for h, s in sayilar.items() if s < 3]
        aralik = f"en çok {ust}" if tur == 1 else f"{alt} ve üstü"
        print(f"  Tur {tur} ({aralik} harf): {len(cevaplar)} soru | harf başına en az: "
              f"{min(sayilar.values())} | az olanlar (<3): {' '.join(az) or 'yok'}")


KONTROL_PROMPTU = """Aşağıda Türkçe bir kelime oyununa eklenecek tanım-cevap çiftleri var. Otomatik altyazıdan
geldikleri için yazım hatası ya da yanlış cevap içerebilirler. Oyuncu tanımı okuyup cevabı harf harf bulur.
Tanımdaki "..." cevabın yerleşeceği boşluktur. Her çift için karar ver:

- "uygun": cevap tanımın anlamına uyuyor ve doğru yazılmış.
- "duzelt": cevap doğru ama cevapta ya da tanımda yazım/altyazı hatası var ("Bolonya" -> "Polonya",
  "Rabtiye" -> "Raptiye"). İkisinin de doğru halini yaz. Yalnızca yazımı düzelt, başka bir cevap önerme,
  tanımı yeniden yazma.
- "uygunsuz": cevap tanıma uymuyor, tanım anlaşılmıyor ya da eksik, veya doğruluğundan emin değilsin.
  Yanlış soru eklemektense doğru soruyu elemek daha iyidir.

Cevap büyük harfle verilir; büyük harf, noktalama ve kesme işareti eksikliği hata değildir.
Her çift için bir sonuç döndür. "neden" alanına "duzelt" ve "uygunsuz" için kısa bir açıklama yaz, "uygun" için
boş bırak. "tanim" ve "cevap" alanlarını yalnızca "duzelt" için doldur, diğerlerinde boş bırak.

SADECE JSON döndür: {"sonuclar": [{"no": 1, "karar": "uygun|duzelt|uygunsuz", "tanim": "", "cevap": "", "neden": ""}]}

ÇİFTLER:
__LISTE__"""

KONTROL_SEMASI = {
    "type": "object", "additionalProperties": False, "required": ["sonuclar"],
    "properties": {"sonuclar": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["no", "karar", "tanim", "cevap", "neden"],
        "properties": {
            "no": {"type": "integer"},
            "karar": {"type": "string", "enum": ["uygun", "duzelt", "uygunsuz"]},
            "tanim": {"type": "string"}, "cevap": {"type": "string"}, "neden": {"type": "string"},
        },
    }}},
}


def _kontrol_anahtari(k):
    return f"{KONTROL}|{norm(k['tanim'])}|{norm(k['cevap'])}"


def _model_kontrolu(kayitlar):
    """Kayıtları modele kontrol ettirir. {anahtar: sonuç} döndürür; yanıt alınamayanlar sözlükte yer almaz."""
    sonuclar = {}
    if os.path.exists(KONTROL_ONBELLEK):
        with open(KONTROL_ONBELLEK, encoding="utf-8") as f:
            sonuclar = json.load(f)
    sorulacak = [k for k in kayitlar if _kontrol_anahtari(k) not in sonuclar]
    for i in range(0, len(sorulacak), 25):
        grup = sorulacak[i : i + 25]
        print(f"  Anlam ve yazım kontrolü ({KONTROL}): {i + len(grup)}/{len(sorulacak)}")
        prompt = KONTROL_PROMPTU.replace(
            "__LISTE__", "\n".join(f"{n}. TANIM: {k['tanim']} | CEVAP: {k['cevap']}" for n, k in enumerate(grup, 1)))
        try:
            ham = _ollama(prompt) if KONTROL == "ollama" else _anthropic(prompt, 16000, KONTROL_SEMASI)
            yanit = json_ayikla(ham)
        except Exception as e:
            print(f"  Kontrol yapılamadı, kalan sorular eklenmedi: {type(e).__name__}: {e}")
            break
        for y in yanit:
            if (isinstance(y, dict) and y.get("no") in range(1, len(grup) + 1)
                    and y.get("karar") in ("uygun", "duzelt", "uygunsuz")):
                sonuclar[_kontrol_anahtari(grup[y["no"] - 1])] = y
        with open(KONTROL_ONBELLEK, "w", encoding="utf-8") as f:
            json.dump(sonuclar, f, ensure_ascii=False, indent=1)
    return sonuclar


# Tanımlarda sık geçen, anlam karşılaştırmasına katkısı olmayan sözler
DOLGU_KOKLERI = ("anlam", "manas", "kelim", "sözcü", "ifade", "deyim", "tabir")
DOLGU_SOZLERI = set("bir ve veya ya da ile için olan gibi adı ad verilen kullanılan gelen genellikle bazı çok daha "
                    "en bu o şey kimse olarak".split())
_SAPKASIZ = str.maketrans("âîûÂÎÛ", "aiuAİU")


def sozluk_anahtari(s):
    """Madde başlığını karşılaştırma için sadeleştirir: şapka, boşluk, tire ve parantez içi atılır."""
    s = re.sub(r"\([^)]*\)", "", s).translate(_SAPKASIZ).replace("-", " ")
    return norm(s).replace(" ", "")


class Sozluk:
    """TDK sözlüğünde cevabı ve tanımı arar. Benzerlik, ortak kelime köklerinin nadirlik ağırlıklı oranıdır (0-1)."""
    DOGRULA = 0.20          # cevabın kendi sözlük anlamı tanıma bu kadar benziyorsa doğru say
    DUZELT = 0.45           # sözlükte olmayan cevabı düzeltmek için gereken anlam benzerliği...
    DUZELT_YAZIM = 0.75     # ...ve yazım benzerliği

    def __init__(self, yol=SOZLUK_DOSYASI):
        if not os.path.exists(yol):
            sys.exit(f"Sözlük dosyası bulunamadı: {yol}")
        with gzip.open(yol, "rt", encoding="utf-8") as f:
            maddeler = json.load(f)  # [[başlık, [anlam, ...]], ...]
        # Yalnızca büyük harfle yazılan başlıklar özel addır ("Türk"); "Güneş/güneş" gibi ikisi de olanlar sayılmaz
        self.cins_adlar = {b for b, _ in maddeler if not b[:1].isupper()}
        self.ozel_adlar = {b for b, _ in maddeler if b[:1].isupper()}
        self.anlamlar, self.basliklar = [], collections.defaultdict(list)  # başlık anahtarı -> anlam sıraları
        sayac, self.dizin = collections.Counter(), collections.defaultdict(list)
        for baslik, anlamlar in maddeler:
            sira = self.basliklar[sozluk_anahtari(baslik)]
            for a in anlamlar:
                kokler = self.kokler(a)
                sira.append(len(self.anlamlar))
                for k in kokler:
                    self.dizin[k].append(len(self.anlamlar))
                sayac.update(kokler)
                self.anlamlar.append((baslik, kokler))
        n = len(self.anlamlar)
        self.nadirlik = collections.defaultdict(lambda: math.log(n), {k: math.log(n / (1 + c)) for k, c in sayac.items()})
        self.boylar = [self._boy(k) for _, k in self.anlamlar]

    @staticmethod
    def kokler(metin):
        return {w[:5] for w in norm(metin.translate(_SAPKASIZ)).split()
                if len(w) > 2 and w not in DOLGU_SOZLERI and not w.startswith(DOLGU_KOKLERI)}

    def _boy(self, kokler):
        return math.sqrt(sum(self.nadirlik[k] ** 2 for k in kokler)) or 1

    def bak(self, tanim, cevap):
        """("dogru", None), ("duzelt", yeni cevap) ya da ("bilinmiyor", None)."""
        kokler = self.kokler(tanim.replace("...", " "))
        puan = collections.Counter()
        for k in kokler:
            for i in self.dizin.get(k, ()):
                puan[i] += self.nadirlik[k] ** 2
        boy = self._boy(kokler)
        benzerlik = {i: p / (boy * self.boylar[i]) for i, p in puan.items()}

        adaylar = [cevap]
        if tanim.count("...") == 1:  # "... gibi" + "Hokka": sözlükte "hokka gibi" olarak da ara
            once, sonra = tanim.split("...")
            once_son = re.split(r"[.!?:]\s", once)[-1]
            adaylar.append(f"{once_son} {cevap} {sonra}")
        anahtarlar = [sozluk_anahtari(a) for a in adaylar]
        bulunan = [i for a in anahtarlar for i in self.basliklar.get(a, ())]
        if any(benzerlik.get(i, 0) >= self.DOGRULA for i in bulunan):
            return "dogru", None
        if any(a in self.basliklar for a in anahtarlar):
            return "bilinmiyor", None  # doğru yazılmış bir kelime; yalnızca anlamı doğrulanamadı
        en_iyi = max(((b, self.anlamlar[i][0]) for i, b in benzerlik.items() if b >= self.DUZELT and max(
            difflib.SequenceMatcher(None, a, sozluk_anahtari(self.anlamlar[i][0])).ratio() for a in anahtarlar
        ) >= self.DUZELT_YAZIM), default=None)
        return ("duzelt", re.sub(r"\s*\([^)]*\)\s*", " ", en_iyi[1]).strip()) if en_iyi else ("bilinmiyor", None)


def kontrol_et(kayitlar):
    """Otomatik kontrol. (geçenler, [(kayıt, eleme nedeni)], [doğrulanamadan geçenler]) döndürür;
    geçenlerde yazım düzeltilmiş olabilir."""
    if KONTROL not in ("sozluk", "claude", "ollama"):
        sys.exit(f"BILIRIM_KONTROL '{KONTROL}' olamaz: sozluk, claude ya da ollama yaz.")
    gecen, kalan, belirsiz = [], [], []

    def duzelt(k, tanim, cevap):
        yeni, neden = harfiyen_kaydi(tanim, cevap, k["kategori"], k["guven"], k["kaynak"])
        if not yeni:
            kalan.append((k, f"düzeltilince kurala uymadı: {cevap} ({neden})"))
        elif difflib.SequenceMatcher(None, norm(k["cevap"]), norm(yeni["cevap"])).ratio() < 0.6:
            kalan.append((k, f"model başka bir cevap önerdi: {yeni['cevap']}"))  # yazım düzeltmesi değil
        else:
            if yeni["cevap"] != k["cevap"]:
                print(f"  Düzeltildi: {k['cevap']} -> {yeni['cevap']}")
            gecen.append({**k, **yeni, "kategori": k["kategori"]})

    if not kayitlar:
        return gecen, kalan, belirsiz
    sozluk = Sozluk()
    for k in kayitlar:
        sonuc, cevap = sozluk.bak(k["tanim"], k["cevap"])
        if sonuc == "dogru":
            gecen.append(k)
        elif sonuc == "duzelt":
            duzelt(k, k["tanim"], cevap)
        else:
            belirsiz.append(k)
    print(f"  Sözlük kontrolü: {len(kayitlar)} sorunun {len(kayitlar) - len(belirsiz)} tanesi doğrulandı ya da düzeltildi.")
    if KONTROL == "sozluk":
        return gecen + belirsiz, kalan, belirsiz

    sonuclar = _model_kontrolu(belirsiz)
    for k in belirsiz:
        s = sonuclar.get(_kontrol_anahtari(k))
        if not s:
            kalan.append((k, "kontrol edilemedi, sonraki çalıştırmada yeniden denenir"))
        elif s["karar"] == "uygun":
            gecen.append(k)
        elif s["karar"] == "uygunsuz":
            kalan.append((k, f"anlam kontrolü: {s.get('neden') or 'cevap tanıma uymuyor'}"))
        else:
            duzelt(k, s.get("tanim") or k["tanim"], s.get("cevap") or k["cevap"])
    return gecen, kalan, []


def duzeltmeleri_oku():
    """Elle düzeltilmiş soruları okur: {norm(eski tanım): (yeni tanım, yeni cevap)}. Cevabı boş olanlar oyuna
    alınmaz. Dosya yoksa boş döner."""
    if not os.path.exists(DUZELTILENLER_CSV):
        return {}
    with open(DUZELTILENLER_CSV, newline="", encoding="utf-8-sig") as f:
        return {norm(s["eski_tanim"]): (s["tanim"].strip(), s["cevap"].strip()) for s in csv.DictReader(f)}


def harfiyen_aktar(sessiz=False):
    """Toplanan soruları (Ben Bilirim, Parolla) Harfiyen biçimine çevirir, otomatik kontrolden geçirir ve geçenleri doğrudan oyuna
    ekler (harfiyen_sorular, durum='onaylandi'). Önceden kalmış adaylar da kontrol edilir. Elenenler dosyaya yazılır.
    duzeltilenler.csv'de düzeltilmiş hali bulunan soruların yerine o hali, tekrar kontrol edilmeden eklenir."""
    con = db_ac()
    gorulen = {norm(c) for c in hdb.havuz_cevaplari(con)}  # reddedilenler de: tekrar önerilmesin
    adaylar = hdb.havuz_kayitlari(con, ("aday",))
    aday_cevap = {norm(k["cevap"]) for k in adaylar}

    duzeltmeler = duzeltmeleri_oku()
    yeni, duzeltilen, elenen, tekrar, bu_tur = [], [], [], 0, set()
    for soru, cevap, kat, guven, video_id in con.execute(
        f"SELECT soru, cevap, kategori, guven, video_id FROM {SORULAR} WHERE guven != 'gorsel' ORDER BY id"
    ):
        kaynak = PAROLLA_ID if video_id == PAROLLA_ID else "benbilirim"
        duzeltme = duzeltmeler.get(norm(soru))
        if duzeltme:
            soru, cevap = duzeltme
            if not cevap:  # doğrusu bulunamadığı için bilerek dışarıda bırakılan soru
                continue
            guven = "onayli"
        kayit, neden = harfiyen_kaydi(soru, cevap, kat, guven, kaynak)
        if not kayit:
            elenen.append((soru, cevap, neden))
        elif {norm(kayit["cevap"]), norm(cevap)} & (gorulen | bu_tur):  # kısaltılmadan önceki hali de sayılır
            tekrar += 1
        else:
            bu_tur.add(norm(kayit["cevap"]))
            (duzeltilen if duzeltme else yeni).append(kayit)

    gecen, kalan, belirsiz = kontrol_et(adaylar + yeni)
    gecen = duzeltilen + gecen
    elenen += [(k["tanim"], k["cevap"], neden) for k, neden in kalan]
    eklenecek, terfi = [], 0
    alanlar = [a for a in hdb.HAVUZ_ALANLARI if a not in ("durum", "kaynak")]
    eklenen_cevap = gorulen - aday_cevap
    # Düzeltilen cevap havuzdaki başka bir soruyla ya da bekleyen bir adayla aynı olabilir
    for k in gecen:
        c = norm(k["cevap"])
        eski = next((a for a in adaylar if a["id"] == k.get("id")), None) if "id" in k else None
        if c in eklenen_cevap or (c in aday_cevap and not (eski and norm(eski["cevap"]) == c)):
            tekrar += 1
            continue
        eklenen_cevap.add(c)
        if eski:
            con.execute(f"UPDATE {HAVUZ} SET {', '.join(a + '=%s' for a in alanlar)}, durum='onaylandi' WHERE id=%s",
                        [k.get(a) for a in alanlar] + [k["id"]])
            terfi += 1
        else:
            eklenecek.append({**k, "durum": "onaylandi"})
    hdb.havuza_ekle(con, eklenecek)
    con.commit()

    with open(ELENENLER_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["tanim", "cevap", "neden"])
        w.writerows(elenen)
    print(f"Harfiyen: {len(eklenecek) + terfi} soru oyuna eklendi, {tekrar} soru zaten vardı, "
          f"{len(elenen)} soru elendi (nedenleri: {ELENENLER_CSV}).")
    if belirsiz:  # her çalıştırmada üzerine yazılmasın diye ekleyerek tutulur
        yeni_dosya = not os.path.exists(DOGRULANMAYANLAR_CSV)
        with open(DOGRULANMAYANLAR_CSV, "a", newline="", encoding="utf-8-sig" if yeni_dosya else "utf-8") as f:
            w = csv.writer(f)
            if yeni_dosya:
                w.writerow(["tanim", "cevap"])
            w.writerows((k["tanim"], k["cevap"]) for k in belirsiz)
        print(f"  {len(belirsiz)} soru sözlükten doğrulanamadan eklendi (liste: {DOGRULANMAYANLAR_CSV}).")
    if elenen and not sessiz:
        for neden, n in collections.Counter(e[2].split(":")[0] for e in elenen).most_common():
            print(f"    {n:4}  {neden}")
    if not sessiz or eklenecek or terfi:
        print("  Havuz kapsaması:")
        kapsama_raporu(hdb.havuz_kayitlari(con, ("onaylandi",)))


def harfiyen_onayla(hepsi=False):
    """Supabase'deki aday soruları tek tek onayla -> oyuna girer (durum = onaylandi).
    hepsi=True: sormadan bütün adayları (⚠ doğrulanmamışlar dahil) tek seferde onaylar."""
    con = db_ac()
    adaylar = hdb.havuz_kayitlari(con, ("aday",))
    if not adaylar:
        print("Onay bekleyen aday yok.")
        return
    if hepsi:
        n = con.execute(
            f"UPDATE {HAVUZ} SET durum='onaylandi' WHERE durum='aday' AND id = ANY(%s)",
            ([k["id"] for k in adaylar],),
        ).rowcount
        con.commit()
        supheli = sum(k.get("guven") == "dusuk" for k in adaylar)
        print(f"{n} aday onaylandı ve havuza eklendi ({supheli} tanesi ⚠ doğrulanmamıştı).")
        return
    print(f"{len(adaylar)} aday var.  Enter = onayla,  d = düzelt,  r = reddet,  q = çık\n")
    onaylanan = reddedilen = 0
    for i, k in enumerate(adaylar):
        print(f"[{i + 1}/{len(adaylar)}] Tur {k['tur']} · {k['harf_sayisi']} harf · {k['puan']} puan"
              + ("  ⚠ doğrulanmadı" if k.get("guven") == "dusuk" else ""))
        print(f"  Tanım: {k['tanim']}\n  Cevap: {k['cevap']}")
        girdi = input("  > ").strip().lower()
        if girdi == "q":
            break
        if girdi == "r":
            con.execute(f"UPDATE {HAVUZ} SET durum='reddedildi' WHERE id=%s", (k["id"],))
            con.commit()
            reddedilen += 1
            continue
        if girdi == "d":
            yeni_t = input("  Yeni tanım (boş = aynı): ").strip() or k["tanim"]
            yeni_c = input("  Yeni cevap (boş = aynı): ").strip() or k["cevap"]
            kayit, neden = harfiyen_kaydi(yeni_t, yeni_c, k["kategori"], "onayli")
            if not kayit:
                print(f"  Düzeltilen kayıt Harfiyen kurallarına uymuyor ({neden}), aday olarak kaldı.")
                continue
            if kayit["cevap"] != k["cevap"] and con.execute(
                f"SELECT 1 FROM {HAVUZ} WHERE cevap=%s", (kayit["cevap"],)
            ).fetchone():
                print("  Bu cevap havuzda zaten var, aday olarak kaldı.")
                continue
            alanlar = [a for a in hdb.HAVUZ_ALANLARI if a not in ("durum", "kaynak")]
            con.execute(
                f"UPDATE {HAVUZ} SET {', '.join(a + '=%s' for a in alanlar)}, durum='onaylandi' WHERE id=%s",
                [kayit.get(a) for a in alanlar] + [k["id"]],
            )
        else:
            con.execute(f"UPDATE {HAVUZ} SET durum='onaylandi' WHERE id=%s", (k["id"],))
        con.commit()
        onaylanan += 1
    kalan = len(adaylar) - onaylanan - reddedilen
    print(f"\n{onaylanan} soru havuza eklendi, {reddedilen} reddedildi, {kalan} aday beklemede.")


def sunucu_temizle():
    """Oyundaki (ve onay bekleyen) sorulardan sunucu konuşmasını siler, bilinen cevap hatalarını düzeltir, soru
    olmayanları oyundan çıkarır. Önce listeyi gösterip onay ister; eski halleri SUNUCU_YEDEK_CSV dosyasına ekler."""
    con = db_ac()
    kullanilan = {norm(c) for c in hdb.havuz_cevaplari(con)}
    degisen, cikan = [], []
    for k in hdb.havuz_kayitlari(con):
        if SORU_DEGIL_RE.search(k["tanim"]):
            cikan.append((k, "soru değil"))
            continue
        tanim, cevap = sunucu_sozunu_sil(k["tanim"]), tr_buyuk(cevap_duzelt(k["tanim"], k["cevap"]))
        if norm(cevap) == norm(k["cevap"]):
            cevap = k["cevap"]
        elif norm(cevap) in kullanilan:  # havuzda her cevap bir kez bulunabilir
            cikan.append((k, f"doğru cevabı {cevap} olan başka bir soru zaten var"))
            continue
        if (tanim, cevap) != (k["tanim"], k["cevap"]):
            kullanilan.add(norm(cevap))
            degisen.append((k, tanim, cevap))
    if not degisen and not cikan:
        print("Temizlenecek soru yok.")
        return
    for k, tanim, cevap in degisen:
        print(f"eski: {k['tanim']}  [{k['cevap']}]\nyeni: {tanim}  [{cevap}]\n")
    for k, neden in cikan:
        print(f"oyundan çıkarılacak ({neden}): {k['tanim']}  [{k['cevap']}]")
    print(f"\n{len(degisen)} soru düzeltilecek, {len(cikan)} kayıt oyundan çıkarılacak.")
    if input("Uygulamak için e yaz, vazgeçmek için Enter: ").strip().lower() != "e":
        print("Vazgeçildi, hiçbir şey değişmedi.")
        return
    yeni_dosya = not os.path.exists(SUNUCU_YEDEK_CSV)
    with open(SUNUCU_YEDEK_CSV, "a", newline="", encoding="utf-8-sig" if yeni_dosya else "utf-8") as f:
        w = csv.writer(f)
        if yeni_dosya:
            w.writerow(["id", "eski_cevap", "eski_tanim", "yeni_tanim", "eski_durum", "yeni_cevap"])
        w.writerows([k["id"], k["cevap"], k["tanim"], tanim, k["durum"], cevap] for k, tanim, cevap in degisen)
        w.writerows([k["id"], k["cevap"], k["tanim"], "", k["durum"], ""] for k, _ in cikan)
    for k, tanim, cevap in degisen:
        yeni = {"tanim": tanim}
        if cevap != k["cevap"]:
            yeni.update(cevap=cevap, **harf_bilgisi(cevap))
        con.execute(f"UPDATE {HAVUZ} SET {', '.join(a + '=%s' for a in yeni)} WHERE id=%s", [*yeni.values(), k["id"]])
    for k, _ in cikan:
        con.execute(f"UPDATE {HAVUZ} SET durum='reddedildi' WHERE id=%s", (k["id"],))
    con.commit()
    print(f"Bitti. Eski halleri: {SUNUCU_YEDEK_CSV}")


def hazirla(csv_yolu="sorular.csv", html_yolu="quiz.html"):
    temizle_db()
    disa_aktar(csv_yolu)
    quiz_sayfasi(html_yolu)
    harfiyen_aktar(sessiz=True)  # kontrolden geçen soruları doğrudan oyuna ekler


def otomatik(url, limit=None, dogrula_et=True, csv_yolu="sorular.csv"):
    con = db_ac()
    videolar = playlist_videolari(url)
    if not videolar:
        sys.exit("Listede video bulunamadı. Bağlantının tam ve herkese açık olduğundan emin ol.")
    bitmis = {r[0] for r in con.execute(f"SELECT video_id FROM {VIDEOLAR} WHERE islendi=1")}
    print(f"{len(videolar)} video bulundu, {len(bitmis & {v for v, _ in videolar})} tanesi daha önce işlenmiş.")

    basarisiz, denenen, art_arda_hata = [], 0, 0
    for vid, baslik in videolar:
        satir = con.execute(f"SELECT islendi FROM {VIDEOLAR} WHERE video_id=%s", (vid,)).fetchone()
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
    hazirla(csv_yolu)


# ------------------------------------------------------- oyuna eklemeden toplama (zamanlanmış görev için)
LISTE_URL = "https://www.youtube.com/playlist?list=PLFHwze3b-3Ls"   # Ben Bilirim TV360
KELIME_OYUNU_URL = "https://www.youtube.com/playlist?list=PL8q5DJEEe6TuzIxNbnsG8RUnY_sfHaqOY"   # Kelime Oyunu tv2
TOPLANAN_CSV = "youtube_sorular.csv"
TOPLAMA_HATALARI = "toplama_hatalari.json"   # {video_id: başarısız deneme sayısı}
TOPLAMA_GUNLUGU = "toplama.log"
TOPLANAN_ALANLAR = ["kaynak", "video_id", "video", "kategori", "soru", "cevap", "guven", "tarih"]


# (kaynak sütunu, oynatma listesi, soru çıkarıcı, ağırlık): çalışma başına en çok --limit x ağırlık video işlenir.
# Ağırlık Ben Bilirim'dedir (--limit 3 ile 9 Ben Bilirim + 6 Kelime Oyunu).
TOPLAMA_KAYNAKLARI = [
    ("youtube", LISTE_URL, kural_cikar, 3),
    ("kelimeoyunu", KELIME_OYUNU_URL, kelimeoyunu_cikar, 2),
]


def _toplama_yaz(mesaj):
    with open(TOPLAMA_GUNLUGU, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M')}  {mesaj}\n")
    if sys.stdout:  # pythonw ile çalışırken ekran yoktur
        print(mesaj.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"))


def topla(url=None, limit=3, bekle=20):
    """Her kaynakta transkripti henüz inmemiş en çok limit x ağırlık videodan soru çıkarıp youtube_sorular.csv'ye tekrarsız ekler.
    url verilirse yalnızca o liste, Ben Bilirim kurallarıyla işlenir. Veritabanına bağlanmaz, oyuna soru eklemez.
    İnen transkript transkriptler/ içinde kalır; video böylece bir daha seçilmez. Altyazısı iki kez alınamayan video
    atlanır, 3 video üst üste alınamazsa o kaynak durur. Bir kaynağın hatası öbürünü durdurmaz; YouTube engellerse
    çalışmanın tamamı hemen durur."""
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    kaynaklar = [("youtube", url, kural_cikar, 1)] if url else TOPLAMA_KAYNAKLARI
    gorulen = set()
    try:
        if os.path.exists(TOPLANAN_CSV):
            with open(TOPLANAN_CSV, newline="", encoding="utf-8-sig") as f:
                gorulen = {norm(s["soru"]) for s in csv.DictReader(f)}
        # Dosya Excel'de açıksa Windows yazdırmaz: transkript inip sorular kaybolmasın diye önce burada denenir
        with open(TOPLANAN_CSV, "a", newline="", encoding="utf-8") as f:
            if f.tell() == 0:
                f.write("\ufeff")
                csv.writer(f).writerow(TOPLANAN_ALANLAR)
    except Exception as e:
        _toplama_yaz(f"HATA: {type(e).__name__}: {e}")
        sys.exit(1)

    sorunlu = False
    for kaynak, liste, cikar, agirlik in kaynaklar:
        try:
            tamam = _kaynak_topla(kaynak, liste, cikar, limit * agirlik, bekle, gorulen)
        except YoutubeEngeli as e:
            _toplama_yaz(f"{_kaynak_oneki(kaynak)}YouTube engelledi, çalışma durduruldu: {e}")
            sorunlu = True
            break
        except Exception as e:
            _toplama_yaz(f"{_kaynak_oneki(kaynak)}HATA: {type(e).__name__}: {e}")
            tamam = False
        sorunlu = sorunlu or not tamam
    if sorunlu:
        sys.exit(1)


def _kaynak_oneki(kaynak):
    return "" if kaynak == "youtube" else f"{kaynak}: "


def _kaynak_topla(kaynak, url, cikar, limit, bekle, gorulen):
    """Tek kaynağı işler; altyazılar üst üste alınamadığı için durduysa False döner."""
    onek = _kaynak_oneki(kaynak)
    hatalar = {}
    if os.path.exists(TOPLAMA_HATALARI):
        with open(TOPLAMA_HATALARI, encoding="utf-8") as f:
            hatalar = json.load(f)
    videolar = playlist_videolari(url)
    inmis = {os.path.splitext(d)[0] for d in os.listdir(CACHE_KLASORU)} if os.path.isdir(CACHE_KLASORU) else set()
    bekleyen = [(v, b) for v, b in videolar if v not in inmis and hatalar.get(v, 0) < 2]
    islenen = eklenen = noktalamasiz = 0
    engel = None
    alinamayan = []  # üst üste altyazısı alınamayanlar
    for i, (vid, baslik) in enumerate(bekleyen):
        if islenen >= limit or len(alinamayan) >= 3:
            break
        if i:
            time.sleep(bekle)  # YouTube'a nazik davran
        try:
            metin = transkript_al(vid, engelde_dur=True)
        except YoutubeEngeli as e:
            engel = e  # videonun kusuru değil, hata sayılmaz
            break
        except Exception as e:
            hatalar[vid] = hatalar.get(vid, 0) + 1
            alinamayan.append(vid)
            _toplama_yaz(f"{onek}altyazı alınamadı: {vid} "
                         f"({str(e).strip().splitlines()[0][:150] if str(e).strip() else type(e).__name__})")
            continue
        alinamayan = []
        islenen += 1
        uygun = noktalamali_mi(metin)
        noktalamasiz += not uygun
        sorular = cikar(metin) if uygun else []
        with open(TOPLANAN_CSV, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            for s in sorular:
                if norm(s["soru"]) in gorulen or GORSEL_RE.search(s["soru"]):
                    continue
                gorulen.add(norm(s["soru"]))
                w.writerow([kaynak, vid, baslik, s["kategori"], s["soru"], s["cevap"], s["guven"],
                            time.strftime("%Y-%m-%d")])
                eklenen += 1
    durdu = len(alinamayan) >= 3
    if durdu:  # engel videoya değil bağlantıya ait olabilir: bu denemeler sayılmasın
        for vid in alinamayan:
            hatalar[vid] -= 1
    with open(TOPLAMA_HATALARI, "w", encoding="utf-8") as f:
        json.dump(hatalar, f)
    _toplama_yaz(f"{onek}{islenen} video işlendi, {eklenen} yeni soru, listede toplam {len(gorulen)}, "
                 f"bekleyen video {len(bekleyen) - islenen}"
                 + (f" | {noktalamasiz} videonun altyazısı noktalamasız, soru çıkarılamadı" if noktalamasiz else "")
                 + (" | 3 video üst üste alınamadı, durduruldu" if durdu else ""))
    if engel:
        raise engel
    return not durdu


def dosya(yol, baslik=None):
    con = db_ac()
    with open(yol, encoding="utf-8") as f:
        metin = f.read()
    vid = "dosya_" + re.sub(r"\W+", "_", os.path.basename(yol))
    n = metni_isle(con, vid, baslik or os.path.basename(yol), metin)
    print(f"{n} yeni soru eklendi.")
    hazirla()


# --------------------------------------------------------------------------- Parolla
CEKIM_EKI_RE = re.compile(r"(?:l[ae]r)?(?:[ıiuü]n|[dt][ae]n?|[ae]|[ıiuü])?$")


def tr_kucuk(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


def parolla_tanimi(metin, sozluk):
    """Tamamı büyük harfli Parolla tanımını normal yazıma çevirir. Özel adlar sözlükten ya da kesme işaretinden
    ("AFRİKA'NIN") tanınır; sözlükte olmayan ve kesme işareti almayan özel adlar küçük harfle kalır."""
    metin = re.sub(r"\s+", " ", metin).strip()
    if metin == tr_buyuk(metin):
        metin = tr_kucuk(metin).replace("’", "'")

        def ozel_ad(m):
            w = m.group()
            if metin[m.end():m.end() + 1] == "'":
                return tr_ilk_buyuk(w)
            for kok in (w, CEKIM_EKI_RE.sub("", w)):
                if kok in sozluk.cins_adlar:
                    return w
                if len(kok) > 2 and tr_ilk_buyuk(kok) in sozluk.ozel_adlar:
                    return tr_ilk_buyuk(w)
            return w
        metin = re.sub(r"(?<!')\b[^\W\d_]+", ozel_ad, metin)
    # "vb." içindeki nokta cümle sonu sanılıp soru elenmesin
    metin = re.sub(r"\bv[bs]\.?(?=\s|$)", "ve benzeri", metin)
    metin = re.sub(r"\byada\b", "ya da", metin)   # Parolla'da sık geçen "YADA" yazımı
    if metin.count('"') == 1:
        metin = metin.strip('"')
    return '"' + tr_ilk_buyuk(metin[1:]) if metin.startswith('"') else tr_ilk_buyuk(metin)


def parolla_cevabi(tanim, cevap, sozluk):
    """Parolla kabul edilen yazımları virgülle verir ("Hükümdür, Hükümdar"). Anlamı sözlükten doğrulanan ilkini,
    yoksa sözlükte bulunan ilkini, o da yoksa en baştakini seçer."""
    secenekler = [c for c in (re.sub(r"\s+", " ", c).strip() for c in cevap.split(",")) if c]
    if not secenekler:
        return ""
    return (next((c for c in secenekler if sozluk.bak(tanim, c)[0] == "dogru"), None)
            or next((c for c in secenekler if sozluk_anahtari(c) in sozluk.basliklar), None)
            or secenekler[0])


def parolla_cek(istek, bekle=1.0, bos_sinir=15):
    """API'yi en çok istek kez çağırır, {parolla id: (soru, cevap)} döndürür. Art arda bos_sinir istek yeni soru
    getirmezse ya da site hata verirse durur; o ana kadar gelenler kaybolmaz."""
    sorular, bos = {}, 0
    for n in range(1, istek + 1):
        try:
            r = urllib.request.Request(PAROLLA_URL, headers={"User-Agent": "soru-ajani/1.0", "Accept": "application/json"})
            with urllib.request.urlopen(r, timeout=30) as y:
                veri = json.load(y)
            gelen = {s["id"]: (s["question"], s["answer"]) for s in veri if s.get("question") and s.get("answer")}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"  Parolla isteği başarısız, durduruldu: {type(e).__name__}: {e}")
            break
        bos = 0 if gelen.keys() - sorular.keys() else bos + 1
        sorular.update(gelen)
        if n % 10 == 0:
            print(f"  {n}/{istek} istek, {len(sorular)} farklı soru")
        if bos >= bos_sinir:
            break
        if n < istek:
            time.sleep(bekle)  # siteyi yorma
    return sorular


def parolla(istek=None, dene=False):
    """Parolla'nın sınırsız modundan soru çeker. dene=True: veritabanına dokunmaz, sonucu CSV'ye yazar."""
    ham = parolla_cek(istek or (5 if dene else 100))
    if not ham:
        sys.exit("Parolla'dan soru alınamadı.")
    sozluk = Sozluk()
    sorular = []
    for soru, cevap in ham.values():
        tanim = parolla_tanimi(soru, sozluk)
        cevap = parolla_cevabi(tanim, cevap, sozluk)
        if re.search(r"simgesi|sembolü|kısaltması", tanim) and len(cevap) <= 3:
            continue  # "Zirkonyum'un simgesi" -> "zr": kelime değil
        sorular.append((tanim, cevap))
    print(f"Parolla: {len(ham)} farklı soru alındı.")

    if dene:
        kayitlar, elenen = [], []
        for tanim, cevap in sorular:
            kayit, neden = harfiyen_kaydi(tanim, cevap, kaynak=PAROLLA_ID)
            kayitlar.append(kayit) if kayit else elenen.append((tanim, cevap, neden))
        gecen, kalan, belirsiz = kontrol_et(kayitlar)
        elenen += [(k["tanim"], k["cevap"], neden) for k, neden in kalan]
        supheli = {id(k) for k in belirsiz}
        with open(PAROLLA_ONIZLEME_CSV, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["tanim", "cevap", "durum"])
            w.writerows((k["tanim"], k["cevap"], "sözlükten doğrulanamadı" if id(k) in supheli else "doğrulandı")
                        for k in gecen)
            w.writerows((t, c, f"elendi: {neden}") for t, c, neden in elenen)
        print(f"Deneme: {len(gecen)} soru eklenebilir, {len(elenen)} soru elenir. Oyuna bir şey eklenmedi "
              f"(liste: {PAROLLA_ONIZLEME_CSV}).")
        return

    con = db_ac()
    con.execute(f"INSERT INTO {VIDEOLAR}(video_id, baslik, islendi) VALUES (%s,%s,1) ON CONFLICT (video_id) DO NOTHING",
                (PAROLLA_ID, "Parolla"))
    yeni = sum(bool(soru_ekle(con, PAROLLA_ID, {"soru": t, "cevap": c, "kategori": "Parolla"})) for t, c in sorular)
    con.commit()
    print(f"  {yeni} yeni soru kaydedildi.")
    hazirla()


# ------------------------------------------------------------------ kullanım komutları
def sor(adet, kategori=None):
    con = db_ac()
    sql, arg = f"SELECT soru, cevap, kategori, guven FROM {SORULAR}", ()
    if kategori:
        sql, arg = sql + " WHERE kategori ILIKE %s", (f"%{kategori}%",)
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
        f"SELECT soru, cevap, kategori FROM {SORULAR} WHERE soru ILIKE %s OR cevap ILIKE %s", (k, k)
    ):
        print(f"({kat}) {soru}\n   -> {cevap}\n")


def istatistik():
    con = db_ac()
    v = con.execute(f"SELECT COUNT(*), SUM(islendi) FROM {VIDEOLAR}").fetchone()
    print(f"Videolar: {v[0]} (tamamlanan: {v[1] or 0})")
    print(f"Toplam soru: {con.execute(f'SELECT COUNT(*) FROM {SORULAR}').fetchone()[0]}")
    supheli = con.execute(f"SELECT COUNT(*) FROM {SORULAR} WHERE guven = 'dusuk'").fetchone()[0]
    print(f"Doğrulanamayan (⚠): {supheli}")
    for kat, n in con.execute(f"SELECT kategori, COUNT(*) FROM {SORULAR} GROUP BY kategori ORDER BY 2 DESC"):
        print(f"  {kat}: {n}")
    havuz = dict(con.execute(f"SELECT durum, COUNT(*) FROM {HAVUZ} GROUP BY durum").fetchall())
    print(f"Harfiyen havuzu: {havuz.get('onaylandi', 0)} onaylı (oyunda), {havuz.get('aday', 0)} onay bekleyen aday, "
          f"{havuz.get('reddedildi', 0)} reddedilmiş")


def main():
    p = argparse.ArgumentParser(description="Ben Bilirim otomatik soru çıkarıcı")
    alt = p.add_subparsers(dest="komut", required=True)

    a = alt.add_parser("otomatik", help="liste -> transkript -> sorular -> CSV")
    a.add_argument("url")
    a.add_argument("--limit", type=int)
    a.add_argument("--dogrulama-yok", action="store_true", help="ikinci doğrulama çağrısını atla (Ollama modunda zaten kapalı)")
    a.add_argument("--csv", default="sorular.csv")
    a.add_argument("--havuza-ekle", action="store_true", help="artık gerekmez: sorular zaten doğrudan eklenir")

    d = alt.add_parser("dosya", help="elle kopyalanmış transkript dosyasını işle")
    d.add_argument("yol")
    d.add_argument("--baslik")
    d.add_argument("--havuza-ekle", action="store_true", help="artık gerekmez: sorular zaten doğrudan eklenir")

    t = alt.add_parser("topla", help=f"yeni videolardan soru topla, oyuna ekleme ({TOPLANAN_CSV})")
    t.add_argument("url", nargs="?", help="yalnızca bu listeyi işle (varsayılan: Ben Bilirim ve Kelime Oyunu)")
    t.add_argument("--limit", type=int, default=3, help="video sayısı katsayısı: Ben Bilirim 3 katı, Kelime Oyunu 2 katı (varsayılan 3)")

    pa = alt.add_parser("parolla", help="Parolla'nın sınırsız modundan soru çek, kontrol et, oyuna ekle")
    pa.add_argument("--istek", type=int, help="kaç istek atılsın (her istek en çok 26 soru; varsayılan 100, --dene ile 5)")
    pa.add_argument("--dene", action="store_true", help=f"oyuna ekleme, sonucu {PAROLLA_ONIZLEME_CSV} dosyasına yaz")

    c = alt.add_parser("disa-aktar")
    c.add_argument("yol", nargs="?", default="sorular.csv")

    s = alt.add_parser("sor")
    s.add_argument("adet", type=int, nargs="?", default=5)
    s.add_argument("--kategori")

    r = alt.add_parser("ara")
    r.add_argument("kelime")

    alt.add_parser("istatistik")
    alt.add_parser("incele", help="⚠ şüpheli soruları tek tek onayla/düzelt/sil")
    alt.add_parser("hazirla", help="temizlik + sorular.csv + quiz.html + kontrol + oyuna ekleme (otomatik komutu bunu kendisi çalıştırır)")
    ha = alt.add_parser("harfiyen-aktar", help="soruları kontrol et, geçenleri doğrudan oyuna ekle")
    ha.add_argument("--dogrudan", action="store_true", help="artık gerekmez: sorular zaten doğrudan eklenir")
    alt.add_parser("sunucu-temizle", help="oyundaki sunucu konuşmasını ve bilinen cevap hatalarını düzelt (önce gösterir, onay ister)")
    ho = alt.add_parser("harfiyen-onayla", help="Supabase'deki adayları tek tek onayla -> oyuna girer")
    ho.add_argument("--hepsi", action="store_true", help="tek tek sormadan bütün adayları onayla")

    arg = p.parse_args()
    if arg.komut == "otomatik":
        otomatik(arg.url, arg.limit, not arg.dogrulama_yok, arg.csv)
    elif arg.komut == "dosya":
        dosya(arg.yol, arg.baslik)
    elif arg.komut == "topla":
        topla(arg.url, arg.limit)
    elif arg.komut == "parolla":
        parolla(arg.istek, arg.dene)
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
        harfiyen_aktar()
    elif arg.komut == "sunucu-temizle":
        sunucu_temizle()
    elif arg.komut == "harfiyen-onayla":
        harfiyen_onayla(arg.hepsi)


if __name__ == "__main__":
    main()
