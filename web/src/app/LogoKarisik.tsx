"use client";

import { useEffect, useRef, useState } from "react";

// Karşılama ekranındaki büyük logo: kutular sabit, içlerindeki harfler teker teker yer değiştirir.
const KUTULAR = [
  { bg: "#FF6B35", deep: "#C94A1E", renk: "#1E1B4B", kenar: false },
  { bg: "#1E1B4B", deep: "#0E0C2E", renk: "#FFF4E0", kenar: false },
  { bg: "#FFFFFF", deep: "#E6D6B8", renk: "#1E1B4B", kenar: true },
  { bg: "#2BB3A3", deep: "#1E8577", renk: "#1E1B4B", kenar: false },
];

const HARFLER: Record<string, string> = {
  H: "M15 13v24M35 13v24M15 25h20",
  A: "M14 37l11-26 11 26M19 29h12",
  R: "M17 37V11h10a7 7 0 0 1 0 14H17M26 25l9 12",
  F: "M17 37V11h17M17 24h14",
};

const ADLAR = Object.keys(HARFLER);
const SIRA = [0, 1, 3, 2];

export default function LogoKarisik() {
  const [gorunen, setGorunen] = useState<string[]>(ADLAR);
  const gercek = useRef<string[]>([...ADLAR]);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let adim = 0;
    let gecikme: number | undefined;
    const aralik = window.setInterval(() => {
      const i = SIRA[adim % 4];
      adim += 1;
      let j = i;
      while (j === i) j = Math.floor(Math.random() * 4);
      const d = gercek.current;
      [d[i], d[j]] = [d[j], d[i]];
      setGorunen((g) => g.map((h, k) => (k === i ? d[i] : h)));
      gecikme = window.setTimeout(() => setGorunen([...d]), 700);
    }, 1600);
    return () => {
      window.clearInterval(aralik);
      window.clearTimeout(gecikme);
    };
  }, []);

  return (
    <div className="logo-karisik">
      <p className="lk-yazi">harfiyen</p>
      <div className="lk-kutular" aria-hidden="true">
      {KUTULAR.map((k, i) => (
        <div key={i} className={`lk-kutu lk-kutu-${i + 1}`}>
          <svg viewBox="0 0 50 54">
            <rect y="4" width="50" height="50" rx="12" fill={k.deep} />
            <rect
              width="50"
              height="50"
              rx="12"
              fill={k.bg}
              stroke={k.kenar ? "#E6D6B8" : undefined}
              strokeWidth={k.kenar ? 2 : undefined}
            />
            {ADLAR.map((h) => (
              <path
                key={h}
                className={gorunen[i] === h ? "acik" : undefined}
                d={HARFLER[h]}
                fill="none"
                stroke={k.renk}
                strokeWidth="7"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ))}
          </svg>
        </div>
      ))}
      </div>
    </div>
  );
}
