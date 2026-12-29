import "./nasil-oynanir.css";

// Kurallar sunucudaki RoomRegistry ile aynı olmalı (süreler, puan)
const ADIMLAR = [
  {
    baslik: "Harf seç",
    metin: "Sırası gelen oyuncu panodan bir harf seçer. Tanım gelir, seçilen harf açık başlar.",
  },
  {
    baslik: "İlk cevap hakkı seçenin",
    metin: "Harfi seçen oyuncunun cevaplamak için 10 saniyesi var.",
  },
  {
    baslik: "Bilemezse butona bas",
    metin: "İlk basan 10 saniyelik cevap hakkını kapar. Yanlış cevap puan götürmez.",
  },
  {
    baslik: "Harfler açılmadan bil",
    metin: "Her harf 10 puan. Süre azaldıkça harfler hızlanarak açılır, açılan her harf 10 puan düşürür.",
  },
];

/** "Nasıl oynanır?" düğmesi ve açtığı kurallar kutusu; dışına tıklayınca ya da Esc ile de kapanır. */
export default function NasilOynanir() {
  return (
    <>
      <button className="secondary-button nasil-dugmesi" type="button" popoverTarget="nasil-oynanir">
        Nasıl oynanır?
      </button>
      <section
        className="nasil-oynanir"
        id="nasil-oynanir"
        popover="auto"
        aria-labelledby="nasil-baslik"
      >
        <h3 id="nasil-baslik">Nasıl oynanır?</h3>
        <ol>
          {ADIMLAR.map(({ baslik, metin }) => (
            <li key={baslik}>
              <strong>{baslik}</strong>
              <span>{metin}</span>
            </li>
          ))}
        </ol>
        <button
          className="secondary-button"
          type="button"
          popoverTarget="nasil-oynanir"
          popoverTargetAction="hide"
        >
          Anladım
        </button>
      </section>
    </>
  );
}
