// Supabase ortam değişkenleri. Bu iki değer tarayıcıya da gider, bu yüzden
// yalnızca publishable (genel) anahtar kullanılır. Secret anahtar asla buraya girmez.
export const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
export const supabasePublishableKey =
  process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "";

export const isSupabaseConfigured = Boolean(supabaseUrl && supabasePublishableKey);

export function requireSupabaseEnv() {
  if (!isSupabaseConfigured) {
    throw new Error(
      "Supabase ayarlı değil: NEXT_PUBLIC_SUPABASE_URL ve NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY tanımlanmalı.",
    );
  }
  return { url: supabaseUrl, key: supabasePublishableKey };
}

// Harfiyen tabloları ortak Supabase projesinde "harfiyen_" önekiyle durur.
export const HARFIYEN_TABLES = {
  sorular: "harfiyen_sorular",
  odalar: "harfiyen_odalar",
  bilirimVideolar: "harfiyen_bilirim_videolar",
  bilirimSorular: "harfiyen_bilirim_sorular",
} as const;
