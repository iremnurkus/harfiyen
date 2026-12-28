"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import "./antrenman.css";
import GeriDugmesi from "./GeriDugmesi";
import HataBildir from "./HataBildir";
import { findLineBreaks } from "./harfler";

type Soru = { definition: string; answer: string };

/** "bildi": doğru cevap verildi, "acildi": cevap gösterildi ya da bütün harfler açıldı */
type Durum = "soru" | "bildi" | "acildi";

type Props = {
  istek: (path: string, init?: RequestInit) => Promise<unknown>;
  onGeri: () => void;
};

function soruMu(deger: unknown): deger is Soru {
  return (
    typeof deger === "object" &&
    deger !== null &&
    "definition" in deger &&
    typeof deger.definition === "string" &&
    "answer" in deger &&
    typeof deger.answer === "string"
  );
}

/** Oyundaki gibi Türkçe harf farkını ve boşlukları yok sayar (İ=I, Ş=S, Ğ=G...). */
function sadelestir(metin: string): string {
  return metin
    .toLocaleUpperCase("tr-TR")
    .normalize("NFD")
    .replace(/[^\p{L}\p{N}]/gu, "");
}

function rastgeleAc(cevap: string, acik: ReadonlySet<number>): Set<number> {
  const kapali = Array.from(cevap, (harf, i) => (harf !== " " && !acik.has(i) ? i : -1)).filter(
    (i) => i >= 0,
  );
  const yeni = new Set(acik);
  if (kapali.length > 0) yeni.add(kapali[Math.floor(Math.random() * kapali.length)]);
  return yeni;
}

/** Tek başına, süresiz ve puansız soru çözme ekranı. */
export default function Antrenman({ istek, onGeri }: Props) {
  const [sorular, setSorular] = useState<Soru[]>([]);
  const [sira, setSira] = useState(0);
  const [soruNo, setSoruNo] = useState(1);
  const [acik, setAcik] = useState<ReadonlySet<number>>(new Set());
  const [durum, setDurum] = useState<Durum>("soru");
  const [bilinen, setBilinen] = useState(0);
  const [girdi, setGirdi] = useState("");
  const [yanlis, setYanlis] = useState(false);
  const [hata, setHata] = useState("");
  // Aynı tohumla ilerledikçe sunucu soruları tekrar etmez
  const konum = useRef({ tohum: 0, atla: 0 });
  const acikMi = useRef(true);

  const yukle = useCallback(async () => {
    try {
      const getir = async () => {
        const { tohum, atla } = konum.current;
        const yanit = await istek(`/api/training/questions?seed=${tohum}&offset=${atla}`);
        return Array.isArray(yanit) ? yanit.filter(soruMu) : [];
      };
      if (konum.current.atla === 0) konum.current.tohum = Math.floor(Math.random() * 2 ** 31);
      let gelen = await getir();
      if (gelen.length === 0 && konum.current.atla > 0) {
        // Havuz bitti: yeni bir karışımla baştan
        konum.current = { tohum: Math.floor(Math.random() * 2 ** 31), atla: 0 };
        gelen = await getir();
      }
      if (gelen.length === 0) throw new Error("Soru bulunamadı.");
      if (!acikMi.current) return;
      konum.current.atla += gelen.length;
      setSorular(gelen);
      setSira(0);
      setAcik(rastgeleAc(gelen[0].answer, new Set()));
    } catch (error) {
      if (!acikMi.current) return;
      console.warn("Antrenman soruları yüklenemedi:", error);
      setHata("Sorular yüklenemedi. Bağlantını kontrol edip tekrar dene.");
    }
  }, [istek]);

  useEffect(() => {
    acikMi.current = true;
    void yukle();
    return () => {
      acikMi.current = false;
    };
  }, [yukle]);

  const soru: Soru | undefined = sorular[sira];

  const cevapla = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!soru || !girdi.trim()) return;
    if (sadelestir(girdi) === sadelestir(soru.answer)) {
      setDurum("bildi");
      setBilinen((n) => n + 1);
    } else {
      setYanlis(true);
    }
    setGirdi("");
  };

  const harfAc = () => {
    if (!soru) return;
    const yeni = rastgeleAc(soru.answer, acik);
    setAcik(yeni);
    if (Array.from(soru.answer).every((harf, i) => harf === " " || yeni.has(i))) setDurum("acildi");
  };

  const sonraki = () => {
    setDurum("soru");
    setGirdi("");
    setYanlis(false);
    setSoruNo((n) => n + 1);
    if (sira + 1 < sorular.length) {
      setSira(sira + 1);
      setAcik(rastgeleAc(sorular[sira + 1].answer, new Set()));
    } else {
      setSorular([]);
      void yukle();
    }
  };

  const hataBildir = async (
    bildirilen: { tanim: string; cevap: string },
    sebep: string,
    aciklama: string,
  ) => {
    await istek("/api/reports", {
      method: "POST",
      body: JSON.stringify({
        definition: bildirilen.tanim,
        answer: bildirilen.cevap,
        reason: sebep,
        note: aciklama,
      }),
    });
  };

  const harfler = soru ? Array.from(soru.answer) : [];
  const uzun = harfler.length > 16;
  const genisKirilma = uzun ? findLineBreaks(harfler, 20) : new Set<number>();
  const darKirilma = uzun ? findLineBreaks(harfler, 11) : new Set<number>();
  const tanimBoyu = soru?.definition.length ?? 0;

  return (
    <section className="game-screen is-antrenman">
      <GeriDugmesi onGeri={onGeri} />
      <div className="game-topbar">
        <span className="game-meta">
          <span className="meta-mod">Antrenman · </span>Soru {soruNo}
        </span>
      </div>

      {soru && (
        <HataBildir
          soru={{ tanim: soru.definition, cevap: soru.answer }}
          onGonder={hataBildir}
        />
      )}

      <div key={soruNo} className={`question-card ${durum === "bildi" ? "is-correct" : ""}`}>
        <div className="question-definition">
          <p
            className={`definition-text ${tanimBoyu > 90 ? "is-long" : tanimBoyu > 55 ? "is-medium" : ""}`}
          >
            {soru?.definition ?? (hata || "Sorular hazırlanıyor…")}
          </p>
        </div>

        <div className="question-content-row">
          <div
            className={`letter-row ${uzun ? "is-long" : harfler.length > 10 ? "is-many" : ""}`}
            aria-label="Cevap harfleri"
          >
            {harfler.map((harf, i) => {
              const bosluk = harf === " ";
              const gorunur = acik.has(i) || durum !== "soru";
              return (
                <span
                  key={i}
                  className={`letter-box ${bosluk ? "is-space" : gorunur ? "is-open" : ""} ${durum === "bildi" && !bosluk && !acik.has(i) ? "was-closed" : ""} ${genisKirilma.has(i) ? "is-break-wide" : ""} ${darKirilma.has(i) ? "is-break-narrow" : ""}`}
                >
                  {bosluk ? "" : gorunur ? harf : "_"}
                </span>
              );
            })}
          </div>
          <div className="question-side-info">
            <span />
            <div className="metric-box points-box" aria-label={`${bilinen} doğru cevap`}>
              {bilinen}
              <small>doğru</small>
            </div>
          </div>
        </div>

        <div className="answer-area">
          {!soru ? (
            hata && (
              <button
                className="buzz-button"
                type="button"
                onClick={() => {
                  setHata("");
                  void yukle();
                }}
              >
                Tekrar dene
              </button>
            )
          ) : durum === "soru" ? (
            <form className="answer-form" onSubmit={cevapla}>
              <input
                aria-invalid={yanlis}
                aria-label="Cevabın"
                autoComplete="off"
                autoFocus
                autoCapitalize="characters"
                className={`answer-input ${yanlis ? "is-yanlis" : ""}`}
                lang="tr"
                onChange={(e) => {
                  setGirdi(e.target.value.toLocaleUpperCase("tr-TR"));
                  setYanlis(false);
                }}
                placeholder={yanlis ? "Olmadı, tekrar dene…" : "Cevabını yaz…"}
                value={girdi}
              />
              <button
                className="primary-button answer-submit"
                type="submit"
                disabled={!girdi.trim()}
              >
                Cevapla <span aria-hidden="true">→</span>
              </button>
            </form>
          ) : (
            <button className="buzz-button" type="button" autoFocus onClick={sonraki}>
              Sonraki soru <span aria-hidden="true">→</span>
            </button>
          )}
        </div>
      </div>

      <div className="antrenman-eylemler">
        <button
          className="secondary-button"
          type="button"
          disabled={!soru || durum !== "soru"}
          // İmleç cevap kutusunda kalsın
          onMouseDown={(e) => e.preventDefault()}
          onClick={harfAc}
        >
          Harf aç
        </button>
        <button
          className="secondary-button"
          type="button"
          disabled={!soru || durum !== "soru"}
          onClick={() => setDurum("acildi")}
        >
          Cevabı göster
        </button>
      </div>
    </section>
  );
}
