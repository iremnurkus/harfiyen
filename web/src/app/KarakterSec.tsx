import AksesuarSeridi from "./AksesuarSeridi";
import Karakter, {
  AKSESUARLAR,
  type AksesuarYeri,
  HAYVANLAR,
  type KarakterSecimi,
} from "./Karakter";
import "./karakter.css";

const YERLER: AksesuarYeri[] = ["bas", "goz", "boyun"];

/** Tek büyük karakter: "Değiştir" sıradaki hayvanı, alttaki şeritten aksesuar takılıp çıkarılır. */
export default function KarakterSec({
  secim,
  onSec,
}: {
  secim: KarakterSecimi;
  onSec: (secim: KarakterSecimi) => void;
}) {
  const takilanlar = YERLER.filter((yer) => secim[yer] > 0).map(
    (yer) => AKSESUARLAR[yer][secim[yer] - 1].ad,
  );
  return (
    <section className="karakter-sec" aria-labelledby="karakter-baslik">
      <h3 id="karakter-baslik">Karakterin</h3>
      <span className="karakter-onizleme">
        <Karakter secim={secim} />
      </span>
      <p className="gizli-metin" aria-live="polite">
        {[HAYVANLAR[secim.hayvan].ad, ...takilanlar].join(", ")}
      </p>
      <button
        className="secondary-button"
        type="button"
        onClick={() => onSec({ ...secim, hayvan: (secim.hayvan + 1) % HAYVANLAR.length })}
      >
        Değiştir
      </button>
      <AksesuarSeridi secim={secim} onSec={onSec} />
    </section>
  );
}
