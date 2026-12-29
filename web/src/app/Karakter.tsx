/** Oyuncunun hayvanı ve aksesuarları. Her sayı ilgili listedeki sıradır; aksesuarlarda 0 "yok" demektir. */
export type KarakterSecimi = { hayvan: number; bas: number; goz: number; boyun: number };
export type AksesuarYeri = "bas" | "goz" | "boyun";

/** Aksesuarın hayvanın üstündeki yeri: x, y, ölçek, açı */
type Yer = [x: number, y: number, olcek: number, aci?: number];
type Hayvan = {
  ad: string;
  /** public/karakterler içindeki çizim */
  dosya: string;
  zemin: string;
  bas: Yer;
  goz: Yer;
  boyun: Yer;
  /** Kulaklık başa göre genişler: x, üst kenar, yatay ve dikey ölçek */
  kulaklik: [x: number, y: number, en: number, boy: number];
  /** Aksesuar takılıyken küçülme oranı */
  olcek?: number;
};
type Aksesuar = { ad: string; dosya: string; ikonAlani: string };

// Yeni hayvan ya da aksesuar listelerin sonuna eklenir: kayıtlı karakterler sıra numarasıyla tutulur.
// Sayılar değişince sunucudaki RoomRegistry.CharacterOptionCounts da güncellenmeli.
export const HAYVANLAR: Hayvan[] = [
  {
    ad: "Kedi",
    dosya: "kedi",
    zemin: "#ffc400",
    bas: [101, 48, 0.85],
    goz: [104, 91, 1],
    boyun: [102, 166, 0.95],
    kulaklik: [102, 46, 1.08, 0.85],
  },
  {
    ad: "Köpek",
    dosya: "kopek",
    zemin: "#1478ff",
    bas: [104, 42, 0.95],
    goz: [105, 81, 0.93],
    boyun: [101, 172, 0.95],
    kulaklik: [104, 40, 1, 0.85],
  },
  {
    ad: "Tavşan",
    dosya: "tavsan",
    zemin: "#ff4a1c",
    bas: [102, 74, 0.72],
    goz: [100, 101, 0.95],
    boyun: [102, 172, 0.95],
    kulaklik: [100, 68, 1.08, 0.72],
  },
  {
    ad: "Panda",
    dosya: "panda",
    zemin: "#00b86b",
    bas: [105, 42, 0.95],
    goz: [103, 93, 1],
    boyun: [102, 170, 1],
    kulaklik: [102, 40, 1.2, 0.9],
  },
  {
    ad: "Tilki",
    dosya: "tilki",
    zemin: "#00b3a1",
    bas: [84, 50, 0.6, -3],
    goz: [102, 81, 0.68, -4],
    boyun: [92, 162, 0.72],
    kulaklik: [86, 46, 0.82, 0.8],
  },
  {
    ad: "Kurbağa",
    dosya: "kurbaga",
    zemin: "#8b2cf5",
    bas: [144, 28, 0.66, 8],
    goz: [102, 54, 1.33, -2],
    boyun: [102, 176, 1],
    kulaklik: [102, 40, 1.42, 0.95],
  },
  {
    ad: "Aslan",
    dosya: "aslan",
    zemin: "#00a7e8",
    bas: [101, 50, 0.9, -3],
    goz: [102, 90, 0.95],
    boyun: [101, 172, 0.9],
    kulaklik: [101, 44, 0.95, 0.85],
  },
  {
    ad: "Penguen",
    dosya: "penguen",
    zemin: "#ff7a00",
    bas: [102, 34, 1.02, -3],
    goz: [102, 91, 0.9],
    boyun: [103, 150, 1],
    kulaklik: [102, 26, 1.1, 1],
  },
  {
    ad: "Ayı",
    dosya: "ayi",
    zemin: "#ff3d8b",
    bas: [104, 43, 1],
    goz: [103, 95, 1.02],
    boyun: [101, 172, 1],
    kulaklik: [101, 42, 1.18, 0.9],
  },
  {
    ad: "Koala",
    dosya: "koala",
    zemin: "#ffd400",
    bas: [103, 46, 0.95],
    goz: [102, 97, 1.2],
    boyun: [101, 172, 0.92],
    kulaklik: [101, 44, 1.02, 0.9],
  },
  {
    ad: "Maymun",
    dosya: "maymun",
    zemin: "#00c2a0",
    bas: [104, 46, 0.95],
    goz: [103, 85, 0.98],
    boyun: [102, 172, 0.95],
    kulaklik: [102, 42, 1.1, 0.85],
  },
  {
    ad: "Domuz",
    dosya: "domuz",
    zemin: "#6a1fe0",
    bas: [104, 48, 0.92],
    goz: [102, 82, 1.1],
    boyun: [102, 174, 1],
    kulaklik: [102, 48, 1.18, 0.85],
  },
  {
    ad: "İnek",
    dosya: "inek",
    zemin: "#e8213c",
    bas: [105, 38, 0.78],
    goz: [104, 78, 0.95],
    boyun: [102, 176, 0.9],
    kulaklik: [103, 36, 0.86, 0.8],
  },
  {
    ad: "Baykuş",
    dosya: "baykus",
    zemin: "#ff2e63",
    bas: [102, 50, 0.9],
    goz: [102, 84, 1.2],
    boyun: [102, 142, 1.15],
    kulaklik: [101, 50, 1.28, 0.75],
  },
  {
    ad: "Kaplan",
    dosya: "kaplan",
    zemin: "#00a878",
    bas: [104, 42, 1],
    goz: [102, 93, 0.98],
    boyun: [102, 172, 1],
    kulaklik: [102, 40, 1.14, 0.85],
  },
  {
    ad: "Civciv",
    dosya: "civciv",
    zemin: "#1f4bff",
    bas: [104, 44, 1.02],
    goz: [102, 91, 1.16],
    boyun: [102, 172, 1],
    kulaklik: [102, 42, 1.2, 0.9],
  },
  {
    ad: "Aksaray malaklısı",
    dosya: "malakli",
    zemin: "#00bcd4",
    bas: [104, 34, 1],
    goz: [103, 84, 1.08],
    boyun: [102, 180, 1],
    kulaklik: [102, 32, 1.22, 0.95],
    olcek: 0.8,
  },
];

export const AKSESUARLAR: Record<AksesuarYeri, Aksesuar[]> = {
  bas: [
    { ad: "Taç", dosya: "tac", ikonAlani: "-52 -57 104 72" },
    { ad: "Silindir şapka", dosya: "silindir", ikonAlani: "-55 -68 112 86" },
    { ad: "Parti şapkası", dosya: "parti", ikonAlani: "-46 -79 95 95" },
    { ad: "Bere", dosya: "bere", ikonAlani: "-56 -65 114 80" },
    { ad: "Kovboy şapkası", dosya: "kovboy", ikonAlani: "-70 -58 144 79" },
    { ad: "Aşçı şapkası", dosya: "asci", ikonAlani: "-55 -76 111 91" },
    { ad: "Kulaklık", dosya: "kulaklik", ikonAlani: "-84 -23 169 110" },
    { ad: "Çiçek tacı", dosya: "cicek", ikonAlani: "-58 -34 116 52" },
  ],
  goz: [
    { ad: "Gözlük", dosya: "gozluk", ikonAlani: "-62 -30 125 61" },
    { ad: "Güneş gözlüğü", dosya: "gunes", ikonAlani: "-62 -24 125 52" },
    { ad: "Kalp gözlük", dosya: "kalpgoz", ikonAlani: "-58 -25 119 52" },
    { ad: "Yıldız gözlük", dosya: "yildizgoz", ikonAlani: "-61 -31 124 60" },
    { ad: "Monokl", dosya: "monokl", ikonAlani: "-22 -31 108 108" },
    { ad: "Korsan bandı", dosya: "korsan", ikonAlani: "-70 -39 144 67" },
  ],
  boyun: [
    { ad: "Papyon", dosya: "papyon", ikonAlani: "-50 -25 101 49" },
    { ad: "Atkı", dosya: "atki", ikonAlani: "-71 -23 145 86" },
    { ad: "Kravat", dosya: "kravat", ikonAlani: "-38 -18 76 74" },
    { ad: "Madalya", dosya: "madalya", ikonAlani: "-45 -25 90 68" },
    { ad: "Çan", dosya: "can", ikonAlani: "-54 -25 109 65" },
  ],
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

export const hayvanCizimi = (hayvan: number) => `/karakterler/${HAYVANLAR[hayvan].dosya}.svg`;

// Aksesuar dosyalarında (0, 0) oturma noktasıdır, çizim 180 birimlik karenin ortasındadır
const AksesuarCizimi = ({ dosya }: { dosya: string }) => (
  <image href={`/karakterler/aksesuar-${dosya}.svg`} x="-90" y="-90" width="180" height="180" />
);

export function AksesuarIkonu({ yer, sira }: { yer: AksesuarYeri; sira: number }) {
  const { dosya, ikonAlani } = AKSESUARLAR[yer][sira - 1];
  return (
    <svg viewBox={ikonAlani} aria-hidden="true">
      <AksesuarCizimi dosya={dosya} />
    </svg>
  );
}

/** Şapka ve boyun aksesuarı kareye sığsın diye hayvan küçülüp aşağı iner; gövdenin altı hep kareyi doldurur. */
function yerlesim(hayvan: Hayvan, sapka: boolean, takili: boolean): string | undefined {
  if (!takili) return undefined;
  const k = hayvan.olcek ?? (sapka ? 0.87 : 0.9);
  const sapkaUstu = sapka ? hayvan.bas[1] - 66 * hayvan.bas[2] : 0;
  return `translate(${100 - 100 * k} ${Math.max(202 - 212 * k, 6 - sapkaUstu * k)}) scale(${k})`;
}

export default function Karakter({ secim }: { secim: KarakterSecimi }) {
  const hayvan = HAYVANLAR[secim.hayvan];
  const takilan = (yer: AksesuarYeri) => AKSESUARLAR[yer][secim[yer] - 1]?.dosya;
  const kulaklik = takilan("bas") === "kulaklik";
  const tak = (yer: AksesuarYeri) => {
    const dosya = takilan(yer);
    if (!dosya) return null;
    const [x, y, olcek, aci = 0] = hayvan[yer];
    const [kx, ky, en, boy] = hayvan.kulaklik;
    return (
      <g
        transform={
          yer === "bas" && kulaklik
            ? `translate(${kx} ${ky}) scale(${en} ${boy})`
            : `translate(${x} ${y}) rotate(${aci}) scale(${olcek})`
        }
      >
        <AksesuarCizimi dosya={dosya} />
      </g>
    );
  };
  return (
    <svg className="karakter" viewBox="0 0 200 200" aria-hidden="true">
      <rect width="200" height="200" fill={hayvan.zemin} />
      <g transform={yerlesim(hayvan, secim.bas > 0 && !kulaklik, secim.bas > 0 || secim.boyun > 0)}>
        <image href={hayvanCizimi(secim.hayvan)} x="-20" y="-20" width="240" height="240" />
        {tak("boyun")}
        {tak("goz")}
        {tak("bas")}
      </g>
    </svg>
  );
}
