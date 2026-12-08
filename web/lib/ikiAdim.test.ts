import { describe, expect, it } from "vitest";
import { dogrulamaGerekli } from "./ikiAdim";

describe("dogrulamaGerekli", () => {
  it("özellik kapalıyken hiçbir yönlendirme yapmaz", () => {
    expect(dogrulamaGerekli("/", true, false, false)).toBe(false);
  });
  it("giriş yapmamış ya da doğrulanmış kullanıcıyı yönlendirmez", () => {
    expect(dogrulamaGerekli("/", false, false, true)).toBe(false);
    expect(dogrulamaGerekli("/belge/1", true, true, true)).toBe(false);
  });
  it("doğrulanmamış kullanıcıyı uygulama sayfalarından doğrulamaya yönlendirir", () => {
    for (const yol of ["/", "/belge/abc", "/hesap", "/admin", "/giris", "/kayit"]) {
      expect(dogrulamaGerekli(yol, true, false, true), yol).toBe(true);
    }
  });
  it("doğrulama, çıkış, geri çağrı ve hukuki sayfalar serbest kalır (döngü olmaz)", () => {
    for (const yol of ["/dogrulama", "/auth/cikis", "/auth/2fa-tamam", "/auth/callback", "/parola-yenile", "/aydinlatma", "/kullanim-sartlari"]) {
      expect(dogrulamaGerekli(yol, true, false, true), yol).toBe(false);
    }
  });
  it("ön ek hilesi serbest sayılmaz", () => {
    expect(dogrulamaGerekli("/dogrulama-sahte", true, false, true)).toBe(true);
    expect(dogrulamaGerekli("/auth/callbackx", true, false, true)).toBe(true);
  });
});
