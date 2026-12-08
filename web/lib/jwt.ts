/** Supabase erişim jetonundan `session_id` taleğini okur. İMZA DOĞRULANMAZ: yalnızca, jetonu Supabase'e zaten doğrulatmış
 *  kod (middleware'de getUser) tarafından arayüz yönlendirmesi için kullanılır. Güvenlik kararını API verir. */
export function jwtSessionId(token?: string | null): string | null {
  if (!token) return null;
  const p = token.split(".");
  if (p.length !== 3) return null;
  try {
    const b64 = p[1].replace(/-/g, "+").replace(/_/g, "/");
    const json = JSON.parse(atob(b64.padEnd(Math.ceil(b64.length / 4) * 4, "=")));
    const sid = json?.session_id;
    return typeof sid === "string" && /^[0-9a-f-]{36}$/i.test(sid) ? sid : null;
  } catch {
    return null;
  }
}
