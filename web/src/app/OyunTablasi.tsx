import type { CSSProperties, ReactNode } from "react";
import Karakter, { HAYVANLAR, karakterOku } from "./Karakter";
import "./oyun-tablasi.css";

type TablaOyuncusu = { ad: string; karakter?: string | null };
type Kutu = { slotId: number; letter: string; points: number; isResolved: boolean };

/** Tablanın renkli yarısında duran oyuncu; karakteri yoksa adının baş harfi görünür. */
function BuyukKarakter({ oyuncu }: { oyuncu: TablaOyuncusu }) {
  const secim = karakterOku(oyuncu.karakter);
  return (
    <span className="tabla-karakter" aria-hidden="true">
      {secim ? (
        <Karakter secim={secim} />
      ) : (
        <span className="tabla-harfi">
          {oyuncu.ad.replace(/^Bot\s+/i, "").slice(0, 1).toLocaleUpperCase("tr-TR")}
        </span>
      )}
    </span>
  );
}

/** Harf seçme: solda sırası gelen oyuncu kendi renginde, sağda harfler. */
export function SecimTablasi({
  oyuncu,
  siraBende,
  secebilir,
  kutular,
  onSec,
}: {
  oyuncu?: TablaOyuncusu;
  siraBende: boolean;
  secebilir: boolean;
  kutular: Kutu[];
  onSec: (slotId: number) => void;
}) {
  const secim = karakterOku(oyuncu?.karakter);
  return (
    <div className="oyun-tablasi is-secim">
      <div
        className="tabla-renkli"
        style={secim ? { background: HAYVANLAR[secim.hayvan].zemin } : undefined}
      >
        {oyuncu && <BuyukKarakter oyuncu={oyuncu} />}
      </div>
      <div className="tabla-beyaz">
        <h2>{siraBende ? "Sıra sende, bir harf seç" : `${oyuncu?.ad ?? "Sıradaki oyuncu"} harf seçiyor`}</h2>
        <div className="board-grid">
          {kutular.map((kutu) => {
            const canSelect = secebilir && !kutu.isResolved;
            return (
              <button
                key={kutu.slotId}
                className={`board-slot ${kutu.isResolved ? "is-resolved" : ""} ${canSelect ? "can-select" : ""}`}
                type="button"
                disabled={!canSelect}
                aria-label={`${kutu.letter} harfi, ${kutu.points} puan${kutu.isResolved ? ", çözüldü" : ""}`}
                onClick={() => onSec(kutu.slotId)}
              >
                <span className="slot-letter">{kutu.letter}</span>
                <span className="slot-points">{kutu.points} P</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

// Kutu genişliğine oranlar; oyun-tablasi.css'teki .harf-satiri ile aynı olmalı
const HARF_ARASI = 0.13;
const KELIME_ARASI = 0.5;
const SATIR_BOYU = 1.35;

/** Kelimeler bölünmeden verilen alana sığan en büyük kutu genişliği (px). */
function kutuBoyu(kelimeler: number[], en: number, boy: number, enBuyuk: number): number {
  for (let kutu = enBuyuk; kutu > 14; kutu--) {
    let satir = 1;
    let dolu = 0;
    let sigar = true;
    for (const harf of kelimeler) {
      const kelime = kutu * (harf + (harf - 1) * HARF_ARASI);
      if (kelime > en) sigar = false;
      if (dolu > 0 && dolu + kutu * KELIME_ARASI + kelime > en) {
        satir += 1;
        dolu = kelime;
      } else {
        dolu += (dolu > 0 ? kutu * KELIME_ARASI : 0) + kelime;
      }
    }
    if (sigar && satir * kutu * SATIR_BOYU <= boy) return kutu;
  }
  return 14;
}

/** Tanımın punto büyüklüğü (px, bilgisayar boyunda); uzadıkça küçülür. */
const tanimBoyu = (uzunluk: number) =>
  uzunluk > 145 ? 25 : uzunluk > 90 ? 30 : uzunluk > 55 ? 38 : 50;

/** Soru: solda tanım, puan ve süre; sağda harfler ve cevap alanı (children). Biri cevap verirken sol yarı lacivert olur, karakteri gelir. */
export function SoruTablasi({
  tanim,
  harfler,
  oncekiHarfler,
  dogru,
  cevaplayan,
  puan,
  puanAdi = "puan",
  kalanSure,
  toplamSure = 1,
  cevapSuresi = false,
  children,
}: {
  tanim: string;
  harfler: string[];
  oncekiHarfler?: string[];
  dogru: boolean;
  cevaplayan?: TablaOyuncusu;
  puan: number;
  puanAdi?: string;
  /** Verilmezse sayaç görünmez (antrenman süresizdir) */
  kalanSure?: number;
  toplamSure?: number;
  cevapSuresi?: boolean;
  children: ReactNode;
}) {
  const kelimeler: { harf: string; sira: number }[][] = [[]];
  harfler.forEach((harf, sira) => {
    if (harf === " ") kelimeler.push([]);
    else kelimeler[kelimeler.length - 1].push({ harf, sira });
  });
  const uzunluklar = kelimeler.map((kelime) => kelime.length);

  return (
    <div className={`oyun-tablasi soru-tablasi ${dogru ? "is-correct" : ""} ${cevaplayan ? "is-cevaplaniyor" : ""}`}>
      <div className="tabla-renkli">
        <div className="soru-yarisi" style={{ "--punto": tanimBoyu(tanim.length) } as CSSProperties}>
          <p className="soru-tanimi">{tanim}</p>
          <div className="soru-olculeri">
            <div className="soru-puani" aria-label={`${puan} ${puanAdi}`}>
              {puan}
              <small>{puanAdi}</small>
            </div>
            {kalanSure !== undefined && (
              <div
                className={`soru-suresi ${kalanSure <= (cevapSuresi ? 5 : 10) ? "is-low" : ""}`}
                style={{ "--kalan": Math.min(1, kalanSure / toplamSure) } as CSSProperties}
                role="timer"
                aria-label={`${cevapSuresi ? "Cevap" : "Kelime"} için kalan süre: ${kalanSure} saniye`}
              >
                {kalanSure}
              </div>
            )}
          </div>
        </div>
        {cevaplayan && <BuyukKarakter oyuncu={cevaplayan} />}
      </div>

      <div className="tabla-beyaz">
        <div
          className="harf-satiri"
          style={
            {
              "--genis": kutuBoyu(uzunluklar, 530, 290, 60),
              "--dar": kutuBoyu(uzunluklar, 332, 230, 44),
              // Telefonda oyun klavyesi açıkken (klavye.css)
              "--kisa": kutuBoyu(uzunluklar, 332, 100, 42),
            } as CSSProperties
          }
          aria-label="Cevap harfleri"
        >
          {kelimeler.map((kelime, k) => (
            <span key={k} className="harf-kelimesi">
              {kelime.map(({ harf, sira }) => (
                <span
                  key={sira}
                  className={`letter-box ${harf ? "is-open" : ""} ${oncekiHarfler?.[sira] === "" ? "was-closed" : ""}`}
                  style={{ "--sira": `${Math.min(sira, 5) * 0.06}s` } as CSSProperties}
                >
                  {harf || "_"}
                </span>
              ))}
            </span>
          ))}
        </div>
        <div className="answer-area">{children}</div>
      </div>
    </div>
  );
}
