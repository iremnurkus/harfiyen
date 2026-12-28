import type { ReactNode } from "react";

/** Oyuncunun hayvanı ve aksesuarları. Her sayı ilgili listedeki sıradır; aksesuarlarda 0 "yok" demektir. */
export type KarakterSecimi = { hayvan: number; bas: number; goz: number; boyun: number };
export type AksesuarYeri = "bas" | "goz" | "boyun";

const CIZGI = "#1e1b4b";

function Gozler({ y = 36 }: { y?: number }) {
  return (
    <g stroke="none">
      <circle cx="25" cy={y} r="3" fill={CIZGI} />
      <circle cx="39" cy={y} r="3" fill={CIZGI} />
      <circle cx="26" cy={y - 1} r="1" fill="#fff" />
      <circle cx="40" cy={y - 1} r="1" fill="#fff" />
    </g>
  );
}

const Agiz = ({ y = 45 }: { y?: number }) => (
  <path d={`M27 ${y}q2.5 3 5 0q2.5 3 5 0`} fill="none" strokeWidth="2" />
);

// Bütün yüzler aynı yerde durur (merkez 32,38; gözler y=36) ki aksesuarlar hepsine otursun
export const HAYVANLAR: { ad: string; zemin: string; govde: string; cizim: ReactNode }[] = [
  {
    ad: "Kedi",
    zemin: "#12b5a5",
    govde: "#ff8a1f",
    cizim: (
      <>
        <path d="M14 33L15 12L29 22ZM50 33L49 12L35 22Z" fill="#ff8a1f" />
        <ellipse cx="32" cy="38" rx="19" ry="17" fill="#ff8a1f" />
        <path d="M32 22v6M26 23l1 4M38 23l-1 4" fill="none" stroke="#b84a00" />
        <Gozler />
        <path d="M29.5 41h5L32 44Z" fill="#e02424" strokeWidth="1.5" />
        <Agiz />
        <path d="M9 38l8 2M9 45l8-1M55 38l-8 2M55 45l-8-1" fill="none" strokeWidth="1.75" />
      </>
    ),
  },
  {
    ad: "Köpek",
    zemin: "#ffc21a",
    govde: "#c4702b",
    cizim: (
      <>
        <ellipse cx="32" cy="38" rx="18" ry="17" fill="#c4702b" />
        <path d="M18 23C8 20 5 32 9 45C15 46 18 36 20 27ZM46 23C56 20 59 32 55 45C49 46 46 36 44 27Z" fill="#6b3410" />
        <ellipse cx="32" cy="46" rx="10" ry="7.5" fill="#ffe9c7" strokeWidth="0" />
        <Gozler />
        <ellipse cx="32" cy="42.5" rx="4" ry="3" fill={CIZGI} strokeWidth="0" />
        <Agiz y={47} />
      </>
    ),
  },
  {
    ad: "Tavşan",
    zemin: "#e02424",
    govde: "#ffffff",
    cizim: (
      <>
        <ellipse cx="22" cy="16" rx="6" ry="14" fill="#fff" />
        <ellipse cx="42" cy="16" rx="6" ry="14" fill="#fff" />
        <path d="M22 8v14M42 8v14" stroke="#ff5c8a" strokeWidth="4" />
        <ellipse cx="32" cy="38" rx="18" ry="17" fill="#fff" />
        <Gozler />
        <path d="M29.5 41h5L32 44Z" fill="#ff5c8a" strokeWidth="1.5" />
        <path d="M29 46h6v5h-6zM32 46v5" fill="#fff" strokeWidth="1.5" />
      </>
    ),
  },
  {
    ad: "Panda",
    zemin: "#1fa84f",
    govde: CIZGI,
    cizim: (
      <>
        <circle cx="16" cy="23" r="7.5" fill={CIZGI} />
        <circle cx="48" cy="23" r="7.5" fill={CIZGI} />
        <ellipse cx="32" cy="38" rx="19" ry="17" fill="#fff" />
        <ellipse cx="24.5" cy="37" rx="5.5" ry="6.5" fill={CIZGI} strokeWidth="0" transform="rotate(25 24.5 37)" />
        <ellipse cx="39.5" cy="37" rx="5.5" ry="6.5" fill={CIZGI} strokeWidth="0" transform="rotate(-25 39.5 37)" />
        <circle cx="25" cy="36" r="2.25" fill="#fff" strokeWidth="0" />
        <circle cx="39" cy="36" r="2.25" fill="#fff" strokeWidth="0" />
        <ellipse cx="32" cy="43" rx="3" ry="2" fill={CIZGI} strokeWidth="0" />
        <Agiz y={46.5} />
      </>
    ),
  },
  {
    ad: "Tilki",
    zemin: "#2f6bff",
    govde: "#f0501e",
    cizim: (
      <>
        <path d="M12 34L11 9L28 22ZM52 34L53 9L36 22Z" fill="#f0501e" />
        <path d="M15 22L14.5 14L20 18.5ZM49 22L49.5 14L44 18.5Z" fill={CIZGI} strokeWidth="0" />
        <path d="M12 32C16 20 48 20 52 32C50 44 40 55 32 55C24 55 14 44 12 32Z" fill="#f0501e" />
        <path d="M13 37C22 37 28 41 32 47C36 41 42 37 51 37C47 47 39 54 32 54C25 54 17 47 13 37Z" fill="#fff" strokeWidth="0" />
        <Gozler y={35} />
        <ellipse cx="32" cy="48.5" rx="3.5" ry="2.75" fill={CIZGI} strokeWidth="0" />
      </>
    ),
  },
  {
    ad: "Kurbağa",
    zemin: "#ff6b35",
    govde: "#2fc02f",
    cizim: (
      <>
        <ellipse cx="32" cy="42" rx="21" ry="14" fill="#2fc02f" />
        <circle cx="23" cy="31" r="8.5" fill="#2fc02f" />
        <circle cx="41" cy="31" r="8.5" fill="#2fc02f" />
        <circle cx="24" cy="32.5" r="5.5" fill="#fff" strokeWidth="1.5" />
        <circle cx="40" cy="32.5" r="5.5" fill="#fff" strokeWidth="1.5" />
        <circle cx="25" cy="33.5" r="2.75" fill={CIZGI} strokeWidth="0" />
        <circle cx="39" cy="33.5" r="2.75" fill={CIZGI} strokeWidth="0" />
        <path d="M20 45q12 8 24 0" fill="none" />
      </>
    ),
  },
  {
    ad: "Aslan",
    zemin: "#7b2ff7",
    govde: "#ffb52e",
    cizim: (
      <>
        <path
          d="M32 12l7 4 8-1 2 8 7 4-2 8 3 7-7 4-2 8-8-1-8 4-8-4-8 1-2-8-7-4 3-7-2-8 7-4 2-8 8 1Z"
          fill="#a8430f"
        />
        <ellipse cx="32" cy="38" rx="16" ry="15.5" fill="#ffb52e" />
        <Gozler />
        <path d="M28.5 41h7L32 45Z" fill={CIZGI} strokeWidth="1.5" />
        <Agiz y={46} />
      </>
    ),
  },
  {
    ad: "Penguen",
    zemin: "#ff3d8b",
    govde: "#26305f",
    cizim: (
      <>
        <ellipse cx="32" cy="37" rx="19" ry="18" fill="#26305f" />
        <path d="M32 31C27 24 16 28 17 38C18 48 26 53 32 53C38 53 46 48 47 38C48 28 37 24 32 31Z" fill="#fff" strokeWidth="0" />
        <Gozler />
        <path d="M26.5 42q5.5-4 11 0L32 48Z" fill="#ffa51f" strokeWidth="2" />
      </>
    ),
  },
  {
    ad: "Ayı",
    zemin: "#00a3e0",
    govde: "#8a4b20",
    cizim: (
      <>
        <circle cx="16" cy="24" r="7.5" fill="#8a4b20" />
        <circle cx="48" cy="24" r="7.5" fill="#8a4b20" />
        <circle cx="16" cy="24" r="3.5" fill="#e0a060" strokeWidth="0" />
        <circle cx="48" cy="24" r="3.5" fill="#e0a060" strokeWidth="0" />
        <ellipse cx="32" cy="38" rx="19" ry="17" fill="#8a4b20" />
        <ellipse cx="32" cy="46" rx="9" ry="7" fill="#f0c088" strokeWidth="0" />
        <Gozler />
        <ellipse cx="32" cy="43" rx="3.5" ry="2.5" fill={CIZGI} strokeWidth="0" />
        <Agiz y={47} />
      </>
    ),
  },
  {
    ad: "Koala",
    zemin: "#e8308c",
    govde: "#8593a8",
    cizim: (
      <>
        <circle cx="13" cy="29" r="10" fill="#8593a8" />
        <circle cx="51" cy="29" r="10" fill="#8593a8" />
        <circle cx="13" cy="30" r="5" fill="#fff" strokeWidth="0" />
        <circle cx="51" cy="30" r="5" fill="#fff" strokeWidth="0" />
        <ellipse cx="32" cy="38" rx="18" ry="17" fill="#8593a8" />
        <Gozler />
        <ellipse cx="32" cy="42" rx="4" ry="6" fill={CIZGI} strokeWidth="0" />
        <path d="M28 50.5q4 2.5 8 0" fill="none" strokeWidth="2" />
      </>
    ),
  },
  {
    ad: "Maymun",
    zemin: "#8fd400",
    govde: "#7a3f1d",
    cizim: (
      <>
        <circle cx="13" cy="38" r="7" fill="#f3b67a" />
        <circle cx="51" cy="38" r="7" fill="#f3b67a" />
        <ellipse cx="32" cy="38" rx="18" ry="17" fill="#7a3f1d" />
        <path
          d="M32 31C28 26 19 28 19 36C19 39 21 41 22 42C20 50 26 53 32 53C38 53 44 50 42 42C43 41 45 39 45 36C45 28 36 26 32 31Z"
          fill="#f3b67a"
          strokeWidth="0"
        />
        <Gozler />
        <path d="M30.5 42v.5M33.5 42v.5" strokeWidth="2" />
        <path d="M26 46q6 5 12 0" fill="none" strokeWidth="2" />
      </>
    ),
  },
  {
    ad: "Domuz",
    zemin: "#0f9d58",
    govde: "#ff7fa8",
    cizim: (
      <>
        <path d="M15 31L14 15L28 22ZM49 31L50 15L36 22Z" fill="#ff5089" />
        <ellipse cx="32" cy="38" rx="19" ry="17" fill="#ff7fa8" />
        <Gozler />
        <ellipse cx="32" cy="45" rx="7.5" ry="5.5" fill="#ff5089" strokeWidth="2" />
        <path d="M29.5 44v2M34.5 44v2" strokeWidth="2.5" />
      </>
    ),
  },
  {
    ad: "İnek",
    zemin: "#ff9500",
    govde: "#ffffff",
    cizim: (
      <>
        <path d="M18 25C12 23 11 16 13 11C16 16 20 18 25 20ZM46 25C52 23 53 16 51 11C48 16 44 18 39 20Z" fill="#ffe28a" />
        <path d="M16 31C9 27 5 31 6 36C10 39 14 38 17 36ZM48 31C55 27 59 31 58 36C54 39 50 38 47 36Z" fill={CIZGI} />
        <ellipse cx="32" cy="38" rx="17" ry="17" fill="#fff" />
        <path d="M36 21.5C46 22 50 32 48 41C40 43 34 36 36 21.5Z" fill={CIZGI} strokeWidth="0" />
        <circle cx="39" cy="36" r="4.5" fill="#fff" strokeWidth="0" />
        <Gozler />
        <ellipse cx="32" cy="48" rx="11" ry="6.5" fill="#ff9db8" strokeWidth="2" />
        <path d="M28 47v1.5M36 47v1.5" strokeWidth="2.5" />
      </>
    ),
  },
  {
    ad: "Baykuş",
    zemin: "#5b2be0",
    govde: "#b5651d",
    cizim: (
      <>
        <path d="M14 34L13 13L27 22ZM50 34L51 13L37 22Z" fill="#b5651d" />
        <ellipse cx="32" cy="38" rx="19" ry="17" fill="#b5651d" />
        <circle cx="24" cy="36" r="8" fill="#fff" strokeWidth="2" />
        <circle cx="40" cy="36" r="8" fill="#fff" strokeWidth="2" />
        <circle cx="25" cy="36" r="4" fill={CIZGI} strokeWidth="0" />
        <circle cx="39" cy="36" r="4" fill={CIZGI} strokeWidth="0" />
        <circle cx="26.5" cy="34.5" r="1.25" fill="#fff" strokeWidth="0" />
        <circle cx="40.5" cy="34.5" r="1.25" fill="#fff" strokeWidth="0" />
        <path d="M29 42h6L32 48Z" fill="#ffc21a" strokeWidth="1.75" />
      </>
    ),
  },
  {
    ad: "Kaplan",
    zemin: "#0a7d3c",
    govde: "#ff9a1f",
    cizim: (
      <>
        <circle cx="17" cy="23" r="7" fill="#ff9a1f" />
        <circle cx="47" cy="23" r="7" fill="#ff9a1f" />
        <ellipse cx="32" cy="38" rx="19" ry="17" fill="#ff9a1f" />
        <path d="M32 22v7M26 23l2 5M38 23l-2 5M14 34l6 2M14 42l6-1M50 34l-6 2M50 42l-6-1" fill="none" strokeWidth="3" />
        <ellipse cx="32" cy="47" rx="9" ry="6.5" fill="#fff" strokeWidth="0" />
        <Gozler />
        <path d="M29 41.5h6L32 45Z" fill="#e02424" strokeWidth="1.5" />
        <Agiz y={47} />
      </>
    ),
  },
  {
    ad: "Civciv",
    zemin: "#d6203a",
    govde: "#ffd21a",
    cizim: (
      <>
        <path d="M32 23C27 18 27 13 30 11C31 14 32 14 33 10C37 13 37 18 32 23Z" fill="#ffd21a" />
        <ellipse cx="32" cy="38" rx="18.5" ry="17" fill="#ffd21a" />
        <circle cx="19" cy="43" r="3" fill="#ff8a1f" strokeWidth="0" />
        <circle cx="45" cy="43" r="3" fill="#ff8a1f" strokeWidth="0" />
        <Gozler />
        <path d="M26.5 43L32 39L37.5 43L32 48Z" fill="#ff7a00" strokeWidth="2" />
        <path d="M27 43h10" strokeWidth="1.5" />
      </>
    ),
  },
];

type Aksesuar = { ad: string; cizim: ReactNode; ikonAlani?: string };

export const AKSESUARLAR: Record<AksesuarYeri, Aksesuar[]> = {
  bas: [
    { ad: "Taç", cizim: <path d="M20 23L17 8L26 14L32 4L38 14L47 8L44 23Z" fill="#ffd21a" /> },
    {
      ad: "Silindir şapka",
      cizim: (
        <>
          <path d="M22 3h20v17H22Z" fill="#3a3580" />
          <path d="M22 14h20v5H22Z" fill="#ff3b3b" strokeWidth="0" />
          <path d="M14 19h36v5H14Z" fill="#3a3580" />
        </>
      ),
    },
    {
      ad: "Parti şapkası",
      cizim: (
        <>
          <path d="M32 4L43 23Q32 27 21 23Z" fill="#ff3b3b" />
          <path d="M27.5 13L41 20M24 19L36 25" stroke="#ffd21a" strokeWidth="3" />
          <circle cx="32" cy="4.5" r="3.5" fill="#ffd21a" strokeWidth="2" />
        </>
      ),
    },
    {
      ad: "Bere",
      cizim: (
        <>
          <circle cx="32" cy="5" r="4" fill="#fff" />
          <path d="M16 22C16 3 48 3 48 22Z" fill="#1478ff" />
          <path d="M14 19Q32 14 50 19V25Q32 20 14 25Z" fill="#ffd21a" />
        </>
      ),
    },
    {
      ad: "Kovboy şapkası",
      ikonAlani: "4 0 56 30",
      cizim: (
        <>
          <path d="M21 20L23 6Q28 2 32 6Q36 2 41 6L43 20Z" fill="#b8651b" />
          <path d="M21.5 15.5h21l.5 5h-22Z" fill="#e02424" strokeWidth="0" />
          <path d="M7 15Q12 21 21 20H43Q52 21 57 15Q55 26 32 26Q9 26 7 15Z" fill="#b8651b" />
        </>
      ),
    },
    {
      ad: "Aşçı şapkası",
      cizim: (
        <>
          <path d="M21 18C13 18 13 7 21 8C22 1 42 1 43 8C51 7 51 18 43 18Z" fill="#fff" />
          <path d="M20 16h24v8H20Z" fill="#fff" />
          <path d="M27 9v4M37 9v4" strokeWidth="1.75" />
        </>
      ),
    },
    {
      ad: "Kulaklık",
      ikonAlani: "4 6 56 46",
      cizim: (
        <>
          <path d="M12 36C10 10 54 10 52 36" fill="none" strokeWidth="7" />
          <path d="M12 36C10 10 54 10 52 36" fill="none" stroke="#ff3b3b" strokeWidth="3" />
          <rect x="6" y="30" width="9" height="16" rx="4" fill="#ff3b3b" />
          <rect x="49" y="30" width="9" height="16" rx="4" fill="#ff3b3b" />
        </>
      ),
    },
    {
      ad: "Çiçek tacı",
      ikonAlani: "8 6 48 26",
      cizim: (
        <>
          <path d="M14 25Q32 13 50 25" fill="none" stroke="#0a7d3c" strokeWidth="4" />
          {[
            [18, 21, "#ff3b3b"],
            [32, 16.5, "#ffd21a"],
            [46, 21, "#b02cff"],
          ].map(([x, y, renk]) => (
            <g key={x} transform={`translate(${x} ${y})`}>
              <path
                d="M0-6.5C4-8 7-4 5-1C8 2 4 7 0 5C-4 7-8 2-5-1C-7-4-4-8 0-6.5Z"
                fill={String(renk)}
                strokeWidth="1.75"
              />
              <circle r="2" fill="#fff" strokeWidth="0" />
            </g>
          ))}
        </>
      ),
    },
  ],
  goz: [
    {
      ad: "Gözlük",
      cizim: (
        <g fill="rgba(255,255,255,.35)" stroke="#e02424" strokeWidth="2.75">
          <circle cx="24" cy="36" r="7" />
          <circle cx="40" cy="36" r="7" />
          <path d="M31 35h2" />
        </g>
      ),
    },
    {
      ad: "Güneş gözlüğü",
      cizim: (
        <>
          <path d="M14 31h36v4C49 44 36 44 34 35h-4C28 44 15 44 14 35Z" fill="#11102b" stroke="#fff" strokeWidth="1.5" />
          <path d="M19 34l4 4M38 34l4 4" stroke="#fff" strokeWidth="1.75" />
        </>
      ),
    },
    {
      ad: "Kalp gözlük",
      cizim: (
        <>
          <path d="M31 34h2" />
          <path d="M24 44L16.5 36C14 31 20 27 24 32C28 27 34 31 31.5 36Z" fill="#ff2e63" strokeWidth="2" />
          <path d="M40 44L32.5 36C30 31 36 27 40 32C44 27 50 31 47.5 36Z" fill="#ff2e63" strokeWidth="2" />
          <path d="M19.5 33.5l2 2M35.5 33.5l2 2" stroke="#fff" strokeWidth="1.75" />
        </>
      ),
    },
    {
      ad: "Yıldız gözlük",
      cizim: (
        <g fill="#ffd21a" strokeWidth="2">
          <path d="M23.5 27l2.7 5.8 6 .7-4.5 4.2 1.3 6.3-5.5-3.2-5.5 3.2 1.3-6.3-4.5-4.2 6-.7Z" />
          <path d="M40.5 27l2.7 5.8 6 .7-4.5 4.2 1.3 6.3-5.5-3.2-5.5 3.2 1.3-6.3-4.5-4.2 6-.7Z" />
        </g>
      ),
    },
    {
      ad: "Monokl",
      cizim: (
        <>
          <path d="M46 40Q51 47 47 54" fill="none" stroke="#ffc21a" strokeWidth="2" />
          <circle cx="40" cy="36" r="7.5" fill="rgba(255,255,255,.35)" strokeWidth="5" />
          <circle cx="40" cy="36" r="7.5" fill="none" stroke="#ffc21a" strokeWidth="2.5" />
        </>
      ),
    },
    {
      ad: "Korsan bandı",
      ikonAlani: "9 24 46 25",
      cizim: (
        <>
          <path d="M14 30L50 32" stroke="#11102b" strokeWidth="3" />
          <path d="M17 31H32C33 40 29 44 24.5 44C20 44 16 40 17 31Z" fill="#11102b" stroke="#fff" strokeWidth="1.25" />
        </>
      ),
    },
  ],
  boyun: [
    {
      ad: "Papyon",
      cizim: (
        <>
          <path d="M32 57L20 50V63ZM32 57L44 50V63Z" fill="#e02424" />
          <circle cx="32" cy="57" r="3.5" fill="#ffd21a" strokeWidth="2" />
        </>
      ),
    },
    {
      ad: "Atkı",
      cizim: (
        <>
          <path d="M38 55l7 0 2 11h-9Z" fill="#1478ff" />
          <path d="M14 49Q32 60 50 49L51 56Q32 67 13 56Z" fill="#1478ff" />
          <path d="M22 53l-1 7M32 55v7M42 53l1 7" stroke="#fff" strokeWidth="2.5" />
        </>
      ),
    },
    {
      ad: "Kravat",
      ikonAlani: "15 48 34 22",
      cizim: (
        <>
          <path d="M20 53L32 57L44 53" fill="none" strokeWidth="6.5" />
          <path d="M20 53L32 57L44 53" fill="none" stroke="#fff" strokeWidth="3" />
          <path d="M29 59L26 68H38L35 59Z" fill="#b02cff" />
          <path d="M27.5 53h9L35 60h-6Z" fill="#b02cff" />
        </>
      ),
    },
    {
      ad: "Madalya",
      cizim: (
        <>
          <path d="M20 51L30 58M44 51L34 58" stroke="#e02424" strokeWidth="4.5" />
          <circle cx="32" cy="58" r="5.75" fill="#ffc21a" />
          <path d="M32 55v6" strokeWidth="1.75" />
        </>
      ),
    },
    {
      ad: "Çan",
      cizim: (
        <>
          <path d="M17 50Q32 60 47 50" fill="none" strokeWidth="6.5" />
          <path d="M17 50Q32 60 47 50" fill="none" stroke="#e02424" strokeWidth="3" />
          <circle cx="32" cy="58" r="5" fill="#ffd21a" />
          <path d="M28 58h8M32 60v2" strokeWidth="1.5" />
        </>
      ),
    },
  ],
};

// İkon, aksesuarın kapladığı alana yakınlaşır
const IKON_ALANI: Record<AksesuarYeri, string> = {
  bas: "12 0 40 28",
  goz: "12 22 40 28",
  boyun: "12 44 40 24",
};

/** Sunucuya giden biçim: "hayvan-baş-göz-boyun", örn. "4-1-0-2". Sunucudaki RoomRegistry de bunu denetler. */
export function karakterYaz({ hayvan, bas, goz, boyun }: KarakterSecimi): string {
  return `${hayvan}-${bas}-${goz}-${boyun}`;
}

export function karakterOku(metin: string | null | undefined): KarakterSecimi | null {
  const parca = /^(\d{1,2})-(\d{1,2})-(\d{1,2})-(\d{1,2})$/.exec(metin ?? "");
  if (!parca) return null;
  const [hayvan, bas, goz, boyun] = parca.slice(1).map(Number);
  return hayvan < HAYVANLAR.length &&
    bas <= AKSESUARLAR.bas.length &&
    goz <= AKSESUARLAR.goz.length &&
    boyun <= AKSESUARLAR.boyun.length
    ? { hayvan, bas, goz, boyun }
    : null;
}

const cizgi = { stroke: CIZGI, strokeWidth: 2.25, strokeLinejoin: "round", strokeLinecap: "round" } as const;

export function AksesuarIkonu({ yer, sira }: { yer: AksesuarYeri; sira: number }) {
  return (
    <svg viewBox={AKSESUARLAR[yer][sira - 1].ikonAlani ?? IKON_ALANI[yer]} aria-hidden="true">
      <g {...cizgi}>{AKSESUARLAR[yer][sira - 1].cizim}</g>
    </svg>
  );
}

export default function Karakter({ secim }: { secim: KarakterSecimi }) {
  const hayvan = HAYVANLAR[secim.hayvan];
  return (
    <svg className="karakter" viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" fill={hayvan.zemin} />
      <g {...cizgi}>
        <ellipse cx="32" cy="68" rx="20" ry="16" fill={hayvan.govde} />
        {hayvan.cizim}
        {secim.boyun > 0 && AKSESUARLAR.boyun[secim.boyun - 1].cizim}
        {secim.goz > 0 && AKSESUARLAR.goz[secim.goz - 1].cizim}
        {secim.bas > 0 && AKSESUARLAR.bas[secim.bas - 1].cizim}
      </g>
    </svg>
  );
}
