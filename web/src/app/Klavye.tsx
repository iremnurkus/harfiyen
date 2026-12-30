"use client";

import { type ReactNode, useEffect, useRef, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import "./klavye.css";

const SATIRLAR = ["ERTYUIOPĞÜ", "ASDFGHJKLŞİ", "ZCVBNMÖÇ"];
const EN_UZUN = 40;

// Telefon ve tablet; bazı kalemli telefonlar asıl girişi "ince" bildirdiği için dar ekranda dokunma yeter
const DOKUNMATIK = "(pointer: coarse), (any-pointer: coarse) and (max-width: 760px)";

function dinle(degisti: () => void) {
  const sorgu = window.matchMedia(DOKUNMATIK);
  sorgu.addEventListener("change", degisti);
  return () => sorgu.removeEventListener("change", degisti);
}

/** Dokunmatik ekranda cevap kutusu telefonun klavyesini açmaz (inputMode="none"), yerine Klavye çizilir. */
export function useOyunKlavyesi(): boolean {
  return useSyncExternalStore(
    dinle,
    () => window.matchMedia(DOKUNMATIK).matches,
    () => false,
  );
}

/** Ekranın altına yapışan Türkçe oyun klavyesi. "Cevapla", `form` kimlikli formu gönderir. */
export default function Klavye({
  deger,
  onDegis,
  form,
  children,
}: {
  deger: string;
  onDegis: (degistir: (onceki: string) => string) => void;
  form: string;
  /** Tuşların üstündeki isteğe bağlı satır (antrenmanda "Harf aç" gibi) */
  children?: ReactNode;
}) {
  const tepsi = useRef<HTMLDivElement>(null);
  const silme = useRef<ReturnType<typeof setTimeout>>(undefined);

  const birak = () => clearTimeout(silme.current);

  // Klavyenin boyu kadar yer açılır. Cevap kutusu altında kalıyorsa sayfa kayar, ama tanım
  // ekrandan çıkmaz.
  useEffect(() => {
    const eleman = tepsi.current;
    if (!eleman) return;
    const kok = document.documentElement;
    const olc = () => kok.style.setProperty("--klavye-boyu", `${eleman.offsetHeight}px`);
    olc();
    const izleyici = new ResizeObserver(olc);
    izleyici.observe(eleman);
    const cevap = document.getElementById(form);
    cevap?.querySelector("input")?.focus({ preventScroll: true });
    if (cevap) {
      const altinda = cevap.getBoundingClientRect().bottom + 12 - (innerHeight - eleman.offsetHeight);
      const tanim = cevap.closest(".soru-tablasi")?.querySelector(".soru-tanimi") ?? cevap;
      const tanimUstu = tanim.getBoundingClientRect().top - 14;
      const kaydir = altinda > 0 ? Math.min(altinda, tanimUstu) : Math.min(0, tanimUstu);
      if (kaydir) window.scrollBy({ top: kaydir, behavior: "instant" });
    }
    return () => {
      izleyici.disconnect();
      kok.style.removeProperty("--klavye-boyu");
      clearTimeout(silme.current);
    };
  }, [form]);

  const bas = (degistir: (onceki: string) => string) => {
    navigator.vibrate?.(8);
    onDegis(degistir);
  };
  const yaz = (harf: string) =>
    bas((onceki) => (onceki.length < EN_UZUN ? onceki + harf : onceki));
  const sil = () => bas((onceki) => onceki.slice(0, -1));
  // Basılı tutunca silmeye devam eder
  const silmeyeBasla = (bekleme: number) => {
    sil();
    clearTimeout(silme.current);
    silme.current = setTimeout(() => silmeyeBasla(80), bekleme);
  };

  // Harf, parmak kalkınca değil değince yazılır. Ekran okuyucunun tıklamasında detail 0 olur.
  const tus = (harf: string, ad = harf, sinif = "") => (
    <button
      key={harf}
      className={`tus ${sinif}`}
      type="button"
      tabIndex={-1}
      aria-label={ad}
      data-harf={harf}
      onPointerDown={() => yaz(harf)}
      onClick={(e) => e.detail === 0 && yaz(harf)}
    >
      {harf === " " ? "boşluk" : harf}
    </button>
  );

  return createPortal(
    <div
      ref={tepsi}
      className="klavye"
      role="group"
      aria-label="Oyun klavyesi"
      // İmleç cevap kutusunda kalsın, basılı tutunca menü açılmasın
      onMouseDown={(e) => e.preventDefault()}
      onContextMenu={(e) => e.preventDefault()}
    >
      {children && <div className="klavye-ust">{children}</div>}
      {SATIRLAR.map((satir, i) => (
        <div className="klavye-satir" key={satir}>
          {Array.from(satir, (harf) => tus(harf))}
          {i === SATIRLAR.length - 1 && (
            <button
              className="tus tus-sil"
              type="button"
              tabIndex={-1}
              aria-label="Sil"
              onPointerDown={() => silmeyeBasla(400)}
              onPointerUp={birak}
              onPointerLeave={birak}
              onPointerCancel={birak}
              onClick={(e) => e.detail === 0 && sil()}
            >
              <svg viewBox="0 0 28 20" aria-hidden="true">
                <path d="M9 2h15a2.5 2.5 0 0 1 2.5 2.5v11A2.5 2.5 0 0 1 24 18H9l-7.5-8zM13.5 6.5l7 7m0-7l-7 7" />
              </svg>
            </button>
          )}
        </div>
      ))}
      <div className="klavye-satir">
        {tus(" ", "Boşluk", "tus-bosluk")}
        <button className="tus tus-cevapla" type="submit" form={form} disabled={!deger.trim()}>
          Cevapla <span aria-hidden="true">→</span>
        </button>
      </div>
    </div>,
    document.body,
  );
}
