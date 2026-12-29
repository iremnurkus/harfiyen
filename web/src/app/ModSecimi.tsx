import Karakter, { type KarakterSecimi } from "./Karakter";
import "./karakter.css";
import "./mod-secimi.css";

export function Taslar({ kelime }: { kelime: string }) {
  return (
    <span className="mod-taslar" aria-hidden="true">
      {Array.from(kelime, (harf, i) => (
        <span key={i}>{harf}</span>
      ))}
    </span>
  );
}

// Şeritlerde duran karakterler: köpek, panda, civciv, kurbağa; antrenmanda aslan
const DORTLU: KarakterSecimi[] = [
  { hayvan: 1, bas: 0, goz: 1, boyun: 0 },
  { hayvan: 3, bas: 3, goz: 0, boyun: 0 },
  { hayvan: 15, bas: 0, goz: 0, boyun: 1 },
  { hayvan: 5, bas: 1, goz: 0, boyun: 0 },
];
const TEK: KarakterSecimi[] = [{ hayvan: 6, bas: 0, goz: 2, boyun: 0 }];

function Serit({ karakterler }: { karakterler: KarakterSecimi[] }) {
  return (
    <span className="mod-serit" aria-hidden="true">
      {karakterler.map((secim) => (
        <span key={secim.hayvan}>
          <Karakter secim={secim} />
        </span>
      ))}
    </span>
  );
}

/** Karşılama ekranı: tek tabla, solda 4 kişilik oyun, sağda antrenman. */
export default function ModSecimi({
  onOyun,
  onAntrenman,
}: {
  onOyun: () => void;
  onAntrenman: () => void;
}) {
  return (
    <div className="mod-secimi">
      <h2 id="room-panel-title">Bugün nasıl oynamak istersin?</h2>

      <div className="mod-tabla">
        <button className="mod-yari" type="button" onClick={onOyun}>
          <Serit karakterler={DORTLU} />
          <span className="mod-bilgi">
            <Taslar kelime="DÖRT" />
            <strong>4 kişilik oyun</strong>
            <span className="mod-aciklama">
              Oda kur ya da kodla katıl. Butona ilk basan cevaplar, en çok puanı toplayan kazanır.
            </span>
            <span className="mod-git">
              Oyuna geç <span aria-hidden="true">→</span>
            </span>
          </span>
        </button>

        <button className="mod-yari is-tek" type="button" onClick={onAntrenman}>
          <Serit karakterler={TEK} />
          <span className="mod-bilgi">
            <Taslar kelime="TEK" />
            <strong>Antrenman</strong>
            <span className="mod-aciklama">
              Tek başına soru çöz. Süre ve puan yok, takılınca harf açabilirsin.
            </span>
            <span className="mod-git">
              Antrenmana başla <span aria-hidden="true">→</span>
            </span>
          </span>
        </button>
      </div>
    </div>
  );
}
