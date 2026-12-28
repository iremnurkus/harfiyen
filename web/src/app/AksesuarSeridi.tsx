"use client";

import { type PointerEvent, useRef } from "react";
import { AKSESUARLAR, AksesuarIkonu, type AksesuarYeri, type KarakterSecimi } from "./Karakter";

const YERLER: AksesuarYeri[] = ["bas", "goz", "boyun"];

/** Bütün aksesuarlar tek satırda: parmakla, fareyle sürükleyerek ya da oklarla yana kayar. */
export default function AksesuarSeridi({
  secim,
  onSec,
}: {
  secim: KarakterSecimi;
  onSec: (secim: KarakterSecimi) => void;
}) {
  const serit = useRef<HTMLDivElement>(null);
  const surukleme = useRef<{ x: number; kaydirma: number; tasindi: boolean } | null>(null);

  const kaydir = (yon: number) =>
    serit.current?.scrollBy({ left: yon * serit.current.clientWidth * 0.75, behavior: "smooth" });

  const basla = (e: PointerEvent<HTMLDivElement>) => {
    // Dokunmatikte tarayıcının kendi kaydırması çalışır
    surukleme.current =
      e.pointerType === "mouse" && e.button === 0
        ? { x: e.clientX, kaydirma: e.currentTarget.scrollLeft, tasindi: false }
        : null;
  };
  const surukle = (e: PointerEvent<HTMLDivElement>) => {
    const s = surukleme.current;
    if (!s || e.buttons === 0) return;
    if (Math.abs(e.clientX - s.x) > 5) s.tasindi = true;
    if (s.tasindi) e.currentTarget.scrollLeft = s.kaydirma - (e.clientX - s.x);
  };

  return (
    <div className="aksesuar-seridi">
      <button className="serit-ok" type="button" aria-label="Sola kaydır" onClick={() => kaydir(-1)}>
        ←
      </button>
      <div
        ref={serit}
        className="aksesuarlar"
        role="group"
        aria-label="Aksesuarlar"
        onPointerDown={basla}
        onPointerMove={surukle}
        onClickCapture={(e) => {
          // Sürükleyip bırakmak aksesuar takmasın
          if (surukleme.current?.tasindi) e.stopPropagation();
          surukleme.current = null;
        }}
      >
        {YERLER.flatMap((yer) =>
          AKSESUARLAR[yer].map(({ ad }, i) => {
            const takili = secim[yer] === i + 1;
            return (
              <button
                key={ad}
                type="button"
                aria-label={ad}
                title={ad}
                aria-pressed={takili}
                onClick={() => onSec({ ...secim, [yer]: takili ? 0 : i + 1 })}
              >
                <AksesuarIkonu yer={yer} sira={i + 1} />
              </button>
            );
          }),
        )}
      </div>
      <button className="serit-ok" type="button" aria-label="Sağa kaydır" onClick={() => kaydir(1)}>
        →
      </button>
    </div>
  );
}
