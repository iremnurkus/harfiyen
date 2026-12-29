import type { ReactNode } from "react";
import Karakter, { karakterOku, type KarakterSecimi } from "./Karakter";
import "./bekleme-odasi.css";

type Oyuncu = {
  id: string;
  name: string;
  seat: number;
  isHost: boolean;
  isReady: boolean;
  isConnected: boolean;
  character?: string | null;
};

// Boş sütunlarda görünen siluetler (HAYVANLAR sırası): kedi, köpek, tilki, aslan
const SILUETLER: KarakterSecimi[] = [0, 1, 4, 6].map((hayvan) => ({
  hayvan,
  bas: 0,
  goz: 0,
  boyun: 0,
}));

function Sutun({ harf, sira, oyuncu }: { harf: string; sira: number; oyuncu?: Oyuncu }) {
  const karakter = karakterOku(oyuncu?.character);
  const durum = oyuncu?.isReady ? "Hazır" : oyuncu?.isConnected ? "Bekliyor" : "Çevrim dışı";
  return (
    <li className={`sutun ${oyuncu ? "is-dolu" : ""}`}>
      {/* key: oyuncu gelince karakteri sütuna zıplayarak çıksın */}
      <span
        className={`sutun-karakter ${oyuncu && !oyuncu.isConnected ? "is-kopuk" : ""}`}
        key={oyuncu?.id ?? "bos"}
        aria-hidden="true"
      >
        {oyuncu && !karakter ? (
          <span className="sutun-harfi">{oyuncu.name.slice(0, 1).toLocaleUpperCase("tr-TR")}</span>
        ) : (
          <Karakter secim={karakter ?? SILUETLER[sira % SILUETLER.length]} />
        )}
      </span>
      <span className="sutun-tas" aria-hidden="true">
        {harf}
      </span>
      <span className="sutun-bilgi">
        <strong>{oyuncu?.name ?? "Bekleniyor"}</strong>
        {oyuncu && (
          <span className={oyuncu.isReady ? "is-hazir" : ""}>
            {oyuncu.isHost ? "Oda sahibi, " : ""}
            {oyuncu.isHost ? durum.toLocaleLowerCase("tr-TR") : durum}
          </span>
        )}
      </span>
    </li>
  );
}

/** Bekleme odası: D, Ö, R, T sütunları oyuncular geldikçe dolar; yandaki kartta oda kodu ve düğmeler (children). */
export default function BeklemeOdasi({
  kod,
  kapasite,
  oyuncular,
  onKopyala,
  children,
}: {
  kod: string;
  kapasite: number;
  oyuncular: Oyuncu[];
  onKopyala: () => void;
  children: ReactNode;
}) {
  return (
    <div className="bekleme">
      <h2 id="room-panel-title" className="gizli-metin">
        Bekleme odası
      </h2>
      <ol className="sutunlar" aria-label="Oyuncular">
        {Array.from({ length: kapasite }, (_, i) => (
          <Sutun
            key={i}
            harf={"DÖRT"[i] ?? ""}
            sira={i}
            oyuncu={oyuncular.find((oyuncu) => oyuncu.seat === i + 1)}
          />
        ))}
      </ol>
      <div className="bekleme-kart">
        <div className="bekleme-kod">
          <span>Oda kodu</span>
          <strong>{kod}</strong>
        </div>
        <button className="copy-button" type="button" onClick={onKopyala}>
          Kodu kopyala
        </button>
        <p className="bekleme-sayi">
          <span>Oyuncular</span>
          <span>
            {oyuncular.length}/{kapasite}
          </span>
        </p>
        {children}
      </div>
    </div>
  );
}
