import type { ReactNode } from "react";
import { preload } from "react-dom";
import AksesuarSeridi from "./AksesuarSeridi";
import Karakter, {
  AKSESUARLAR,
  type AksesuarYeri,
  HAYVANLAR,
  hayvanCizimi,
  type KarakterSecimi,
} from "./Karakter";
import "./karakter.css";

const YERLER: AksesuarYeri[] = ["bas", "goz", "boyun"];

/** Karakterin renginde şerit: solda başlık (children), ortada tek büyük karakter, sağda aksesuarlar ve "Değiştir". */
export default function KarakterSec({
  secim,
  onSec,
  children,
}: {
  secim: KarakterSecimi;
  onSec: (secim: KarakterSecimi) => void;
  children: ReactNode;
}) {
  const takilanlar = YERLER.filter((yer) => secim[yer] > 0).map(
    (yer) => AKSESUARLAR[yer][secim[yer] - 1].ad,
  );
  const siradaki = (secim.hayvan + 1) % HAYVANLAR.length;
  // "Değiştir"e basınca yeni hayvan beklemeden gelsin
  preload(hayvanCizimi(siradaki), { as: "image" });
  return (
    <div className="karakter-sec" style={{ background: HAYVANLAR[secim.hayvan].zemin }}>
      {children}
      <span className="karakter-onizleme">
        <Karakter secim={secim} />
      </span>
      <p className="gizli-metin" aria-live="polite">
        {[HAYVANLAR[secim.hayvan].ad, ...takilanlar].join(", ")}
      </p>
      <div className="karakter-kutu" role="group" aria-label="Karakterin">
        <AksesuarSeridi secim={secim} onSec={onSec} />
        <button
          className="secondary-button"
          type="button"
          onClick={() => onSec({ ...secim, hayvan: siradaki })}
        >
          Değiştir
        </button>
      </div>
    </div>
  );
}
