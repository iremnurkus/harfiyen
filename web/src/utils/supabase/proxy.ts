import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { isSupabaseConfigured, supabasePublishableKey, supabaseUrl } from "./env";

// Supabase oturum çerezlerini her istekte tazeler.
// Harfiyen şu an Supabase Auth kullanmıyor; çerez yoksa hiçbir ağ isteği yapılmaz.
export async function updateSession(request: NextRequest) {
  let response = NextResponse.next({ request });

  const hasAuthCookie = request.cookies
    .getAll()
    .some((cookie) => cookie.name.startsWith("sb-"));

  if (!isSupabaseConfigured || !hasAuthCookie) {
    return response;
  }

  const supabase = createServerClient(supabaseUrl, supabasePublishableKey, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) =>
          response.cookies.set(name, value, options),
        );
      },
    },
  });

  // Oturumu doğrular ve gerekiyorsa yeniler. Bu çağrıyla createServerClient arasına kod koyma.
  await supabase.auth.getClaims();

  return response;
}
