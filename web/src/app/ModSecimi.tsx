import LogoKarisik from "./LogoKarisik";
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

/** Karşılama ekranı: 4 kişilik oyun ya da antrenman seçilir. */
export default function ModSecimi({
  onOyun,
  onAntrenman,
}: {
  onOyun: () => void;
  onAntrenman: () => void;
}) {
  return (
    <div className="mod-secimi">
      <div className="panel-heading">
        <div>
          <h2 id="room-panel-title">
            Bugün nasıl <em>oynamak istersin?</em>
          </h2>
          <p className="panel-lead">Arkadaşlarınla kapış ya da tek başına ısın.</p>
        </div>
        <LogoKarisik />
      </div>

      <button className="mod-kart" type="button" onClick={onOyun}>
        <Taslar kelime="DÖRT" />
        <strong>4 kişilik oyun</strong>
        <span className="mod-aciklama">
          Oda kur ya da kodla katıl. Butona ilk basan cevaplar, en çok puanı toplayan kazanır.
        </span>
        <span className="mod-git">
          Oyuna geç <span aria-hidden="true">→</span>
        </span>
      </button>

      <button className="mod-kart is-antrenman" type="button" onClick={onAntrenman}>
        <Taslar kelime="TEK" />
        <strong>Antrenman</strong>
        <span className="mod-aciklama">
          Tek başına soru çöz. Süre ve puan yok, takılınca harf açabilirsin.
        </span>
        <span className="mod-git">
          Antrenmana başla <span aria-hidden="true">→</span>
        </span>
      </button>
    </div>
  );
}
