"use client";

import { useEffect, useRef } from "react";
import "./odadan-ayril.css";

/** "Odadan ayrıl" düğmesi. `uyari` verilirse önce o metinle onay sorar. */
export default function OdadanAyril({
  uyari,
  onayYazisi,
  onAyril,
}: {
  uyari: string | null;
  onayYazisi: string;
  onAyril: () => void;
}) {
  const pencere = useRef<HTMLDialogElement>(null);

  return (
    <div className="odadan-ayril">
      <button
        className="ayril-dugmesi"
        type="button"
        onClick={() => (uyari ? pencere.current?.showModal() : onAyril())}
      >
        Odadan ayrıl
      </button>

      <dialog ref={pencere} className="ayril-penceresi" aria-labelledby="ayril-baslik">
        <h2 id="ayril-baslik">Odadan ayrılıyor musun?</h2>
        <p>{uyari}</p>
        <div className="ayril-dugmeler">
          <button className="text-button" type="button" onClick={() => pencere.current?.close()}>
            Vazgeç
          </button>
          <button
            className="primary-button"
            type="button"
            onClick={() => {
              pencere.current?.close();
              onAyril();
            }}
          >
            {onayYazisi}
          </button>
        </div>
      </dialog>
    </div>
  );
}

/** Oda kapanınca düşen oyunculara nedenini söyler; oyuncu kapatana kadar durur. */
export function OdaKapandi({ neden, onKapat }: { neden: string; onKapat: () => void }) {
  const pencere = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    pencere.current?.showModal();
  }, []);

  return (
    <dialog
      ref={pencere}
      className="ayril-penceresi"
      aria-labelledby="oda-kapandi-baslik"
      onClose={onKapat}
    >
      <h2 id="oda-kapandi-baslik">Oda kapandı</h2>
      <p>{neden}</p>
      <div className="ayril-dugmeler">
        <button className="primary-button" type="button" onClick={() => pencere.current?.close()}>
          Tamam
        </button>
      </div>
    </dialog>
  );
}
