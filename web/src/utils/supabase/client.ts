import { createBrowserClient } from "@supabase/ssr";
import { requireSupabaseEnv } from "./env";

// Tarayıcıda (Client Component) kullanılacak Supabase istemcisi.
export function createClient() {
  const { url, key } = requireSupabaseEnv();
  return createBrowserClient(url, key);
}
