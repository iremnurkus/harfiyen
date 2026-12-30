import type { FormEvent } from "react";
import GeriDugmesi from "./GeriDugmesi";
import type { KarakterSecimi } from "./Karakter";
import KarakterSec from "./KarakterSec";
import { Taslar } from "./ModSecimi";
import NasilOynanir from "./NasilOynanir";
import "./dort-giris.css";

/** 4 kişilik oyunun girişi: üstte karakter şeridi, altında oyuncu adı | oda kur | kodla katıl. */
export default function DortGiris({
  karakter,
  onKarakter,
  oyuncuAdi,
  onOyuncuAdi,
  odaKodu,
  onOdaKodu,
  gonderiliyor,
  onOdaKur,
  onKatil,
  onGeri,
}: {
  karakter: KarakterSecimi;
  onKarakter: (secim: KarakterSecimi) => void;
  oyuncuAdi: string;
  onOyuncuAdi: (ad: string) => void;
  odaKodu: string;
  onOdaKodu: (kod: string) => void;
  gonderiliyor: boolean;
  onOdaKur: (event: FormEvent<HTMLFormElement>) => void;
  onKatil: (event: FormEvent<HTMLFormElement>) => void;
  onGeri: () => void;
}) {
  return (
    <>
      <div className="dort-ust">
        <GeriDugmesi onGeri={onGeri} />
        <NasilOynanir />
      </div>

      <div className="dort-tabla">
        <KarakterSec secim={karakter} onSec={onKarakter}>
          <h2 id="room-panel-title" className="dort-baslik" aria-label="Dört">
            <Taslar kelime="DÖRT" />
          </h2>
        </KarakterSec>

        <div className="dort-alanlar">
          {/* Ad iki yol için de ortak; Enter ve "zorunlu" uyarısı oda kurma formuna bağlı */}
          <div className="dort-ad">
            <h3>
              <label htmlFor="create-player-name">Oyuncu adın</label>
            </h3>
            <p>Oyunda bu adla görünürsün.</p>
            <input
              autoComplete="nickname"
              form="oda-kur"
              id="create-player-name"
              maxLength={20}
              onChange={(event) => onOyuncuAdi(event.target.value)}
              placeholder="Adını yaz"
              required
              value={oyuncuAdi}
            />
          </div>

          <form className="dort-kur" id="oda-kur" onSubmit={onOdaKur}>
            <h3>Oda kur</h3>
            <p>Kodu arkadaşlarına gönder, dört kişi olunca başlayın.</p>
            <button className="primary-button" type="submit" disabled={gonderiliyor}>
              {gonderiliyor ? "Oda açılıyor..." : "Yeni oda oluştur"}
              <span aria-hidden="true">→</span>
            </button>
          </form>

          <form className="dort-katil" onSubmit={onKatil}>
            <h3>
              <label htmlFor="join-room-code">Kodla katıl</label>
            </h3>
            <p>Arkadaşının gönderdiği oda kodunu yaz.</p>
            <div className="dort-kod">
              <input
                autoCapitalize="characters"
                autoComplete="off"
                id="join-room-code"
                maxLength={6}
                onChange={(event) => onOdaKodu(event.target.value.toLocaleUpperCase("tr-TR"))}
                placeholder="Örn. 4K8M2P"
                required
                value={odaKodu}
              />
              <button className="secondary-button" type="submit" disabled={gonderiliyor}>
                Katıl
              </button>
            </div>
          </form>
        </div>
      </div>
    </>
  );
}
