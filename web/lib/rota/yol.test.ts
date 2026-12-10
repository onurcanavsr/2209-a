import { describe, expect, it } from "vitest";
import { ARALIK, satirUzunlugu, sinirlar, yolNoktalari } from "./yol";
import { ARAC_BOLUM, gorevBaglantisi } from "./gorev";

describe("yolNoktalari", () => {
  it("kullanıcının seçtiği aşama sayısı kadar nokta üretir (1-200)", () => {
    for (const n of [0, 1, 2, 7, 12, 30, 90, 200]) expect(yolNoktalari(n)).toHaveLength(n);
    expect(yolNoktalari(-3)).toHaveLength(0);
    expect(yolNoktalari(4.9)).toHaveLength(4);
  });
  it("noktalar çakışmaz ve ardışık noktalar yakındır (yol kopmaz)", () => {
    for (const n of [7, 31, 120, 200]) {
      const p = yolNoktalari(n);
      const anahtar = new Set(p.map((q) => `${q.x.toFixed(2)}|${q.z.toFixed(2)}`));
      expect(anahtar.size).toBe(n);
      for (let i = 1; i < n; i++) {
        const d = Math.hypot(p[i].x - p[i - 1].x, p[i].z - p[i - 1].z);
        expect(d).toBeLessThanOrEqual(ARALIK * 1.25 + 1e-9);
      }
    }
  });
  it("satır uzunluğu sınırlıdır; büyük rota yalnızca derinlikte uzar", () => {
    expect(satirUzunlugu(1)).toBe(3);
    expect(satirUzunlugu(500)).toBe(10);
    const a = sinirlar(yolNoktalari(30)), b = sinirlar(yolNoktalari(120));
    expect(b.genislik).toBeLessThanOrEqual(9 * ARALIK + 1e-9);
    expect(b.derinlik).toBeGreaterThan(a.derinlik);
  });
  it("yılan düzeni: ikinci satır ters yönde başlar", () => {
    const w = satirUzunlugu(20);
    const p = yolNoktalari(20);
    expect(p[w].x).toBe(p[w - 1].x);
  });
  it("sinirlar boş listede sıfır döner", () => {
    expect(sinirlar([]).genislik).toBe(0);
  });
});

describe("gorevBaglantisi", () => {
  const g = (tool: string, extra = {}) => ({ id: "g1", tool, params: {}, topic_position: 3, ...extra }) as never;
  it("mevcut belge bölümlerine rota ve görev parametreleriyle bağlanır", () => {
    for (const [tool, b] of Object.entries(ARAC_BOLUM)) {
      const u = new URL("http://x" + gorevBaglantisi("d1", "r1", g(tool)));
      expect(u.pathname).toBe("/belge/d1");
      expect(u.searchParams.get("b")).toBe(b);
      expect(u.searchParams.get("rota")).toBe("r1");
      expect(u.searchParams.get("gorev")).toBe("g1");
      expect(u.searchParams.get("konu")).toBe("3");
    }
  });
  it("özet seviyesi taşınır; tekrar ve değerlendirme rota sayfasına gider", () => {
    expect(gorevBaglantisi("d1", "r1", g("summary", { params: { level: "short" } }))).toContain("seviye=short");
    expect(gorevBaglantisi("d1", "r1", g("review"))).toBe("/rota/r1?tekrar=1&gorev=g1");
    expect(gorevBaglantisi("d1", "r1", g("assessment", { params: { kind: "retention", offset: 7 } }))).toBe("/rota/r1?olcum=retention&gorev=g1&gun=7");
    expect(gorevBaglantisi("d1", "r1", g("assessment", { params: { kind: "post", offset: 0 } }))).toBe("/rota/r1?olcum=post&gorev=g1");
  });
});

import { EN } from "@/lib/i18n/en";
import { ARAC_AD, ASAMA_AD, GUN_AD } from "./gorev";

describe("tablo etiketlerinin İngilizcesi", () => {
  it("görev aracı, aşama türü ve gün adları çevrilmiştir", () => {
    const etiketler = [...Object.values(ARAC_AD), ...Object.values(ASAMA_AD), ...GUN_AD,
      "Açık", "Tamamlandı", "Kaçırıldı", "Ön test bekliyor", "Devam ediyor", "Arşivde", "Kolay", "Orta", "Zor", "Tekrar", "İyi"];
    expect(etiketler.filter((e) => !(e in EN))).toEqual([]);
  });
});
