"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";
import "./hata-bildir.css";

const SEBEPLER = [
  { deger: "tanim", yazi: "Tanım hatalı" },
  { deger: "cevap", yazi: "Cevap yanlış" },
  { deger: "yazim", yazi: "Yazım hatası" },
  { deger: "diger", yazi: "Başka bir sorun" },
];

/**
 * "Hata bildir" düğmesi ve açtığı form. Form açıkken oyun ilerleyebilir;
 * bildirim, düğmeye basıldığı andaki soru için gönderilir.
 */
export default function HataBildir<T extends { tanim: string }>({
  soru,
  onGonder,
}: {
  soru: T;
  /** Gönderilemezse oyuncuya gösterilecek mesajla hata fırlatır. */
  onGonder: (soru: T, sebep: string, aciklama: string) => Promise<void>;
}) {
  const pencere = useRef<HTMLDialogElement>(null);
  const [secilenSoru, setSecilenSoru] = useState(soru);
  const [sebep, setSebep] = useState("");
  const [aciklama, setAciklama] = useState("");
  const [gonderiliyor, setGonderiliyor] = useState(false);
  const [hata, setHata] = useState("");
  const [gonderildi, setGonderildi] = useState(false);

  useEffect(() => {
    if (!gonderildi) return;
    const t = setTimeout(() => setGonderildi(false), 4000);
    return () => clearTimeout(t);
  }, [gonderildi]);

  const ac = () => {
    setSecilenSoru(soru);
    setSebep("");
    setAciklama("");
    setHata("");
    setGonderildi(false);
    pencere.current?.showModal();
  };

  const gonder = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGonderiliyor(true);
    setHata("");
    try {
      await onGonder(secilenSoru, sebep, aciklama.trim());
      pencere.current?.close();
      setGonderildi(true);
    } catch (error) {
      setHata(error instanceof Error ? error.message : "Bildirim gönderilemedi.");
    } finally {
      setGonderiliyor(false);
    }
  };

  return (
    <>
      <button className="text-button hata-bildir" type="button" onClick={ac}>
        Hata bildir
      </button>

      <dialog ref={pencere} className="hata-penceresi" aria-labelledby="hata-baslik">
        <form onSubmit={gonder}>
          <h2 id="hata-baslik">Bu soruda ne yanlış?</h2>
          <p className="hata-tanim">{secilenSoru.tanim}</p>

          <div className="hata-sebepler" role="radiogroup" aria-labelledby="hata-baslik">
            {SEBEPLER.map(({ deger, yazi }) => (
              <label key={deger}>
                <input
                  type="radio"
                  name="sebep"
                  value={deger}
                  required
                  checked={sebep === deger}
                  onChange={() => setSebep(deger)}
                />
                {yazi}
              </label>
            ))}
          </div>

          <label className="hata-aciklama">
            {sebep === "diger" ? "Sorunu kısaca yaz" : "Açıklama (istersen)"}
            <textarea
              lang="tr"
              maxLength={300}
              required={sebep === "diger"}
              rows={3}
              value={aciklama}
              onChange={(event) => setAciklama(event.target.value)}
            />
          </label>

          {hata && (
            <p className="hata-mesaji" role="alert">
              {hata}
            </p>
          )}

          <div className="hata-dugmeler">
            <button className="text-button" type="button" onClick={() => pencere.current?.close()}>
              Vazgeç
            </button>
            <button className="primary-button" type="submit" disabled={gonderiliyor || !sebep}>
              {gonderiliyor ? "Gönderiliyor..." : "Gönder"}
            </button>
          </div>
        </form>
      </dialog>

      {gonderildi && (
        <p className="feedback success-feedback" role="status">
          Bildirimin alındı, teşekkürler.
        </p>
      )}
    </>
  );
}
