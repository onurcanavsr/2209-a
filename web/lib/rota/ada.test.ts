import { describe, expect, it } from "vitest";
import { ADA, adaKarma, adaSatirTercihi, adaSatirUzunlugu, adaYerlesimi, yumusakYol } from "./ada";

describe("adaYerlesimi", () => {
  it("aşama sayısı + başlangıç + bitiş kadar düğüm üretir", () => {
    for (const n of [0, 1, 3, 6, 12, 40, 200]) expect(adaYerlesimi(n).noktalar).toHaveLength(n + 2);
    expect(adaYerlesimi(-4).noktalar).toHaveLength(2);
    expect(adaYerlesimi(5.9).noktalar).toHaveLength(7);
  });
  it("adalar çakışmaz ve harita sınırları içinde kalır", () => {
    for (const n of [1, 4, 6, 25, 120]) {
      const { noktalar: p, genislik, yukseklik } = adaYerlesimi(n);
      for (let i = 0; i < p.length; i++) {
        expect(p[i].x).toBeGreaterThanOrEqual(ADA.KENAR_X - 1e-9);
        expect(p[i].x).toBeLessThanOrEqual(genislik - ADA.KENAR_X + 1e-9);
        expect(p[i].y).toBeLessThan(yukseklik - ADA.ALT + ADA.DALGA);
        for (let j = i + 1; j < p.length; j++) expect(Math.hypot(p[i].x - p[j].x, p[i].y - p[j].y)).toBeGreaterThan(ADA.ARALIK_X * 0.9);
      }
    }
  });
  it("ardışık adalar yakındır (yol kopmaz) ve yılan düzeni satır sonunda aynı sütunda kalır", () => {
    const { noktalar: p, satirUzunlugu: w } = adaYerlesimi(30);
    for (let i = 1; i < p.length; i++) expect(Math.hypot(p[i].x - p[i - 1].x, p[i].y - p[i - 1].y)).toBeLessThanOrEqual(ADA.ARALIK_Y + ADA.DALGA * 2);
    expect(p[w].x).toBe(p[w - 1].x);        // ikinci satır, ilk satırın bittiği yerden başlar
    expect(p[w + 1].x).toBeLessThan(p[w].x); // ve ters yöne gider
  });
  it("küçük rota tek satırdır, büyük rota 4'lü satırlarla aşağı uzar", () => {
    expect(adaSatirUzunlugu(3)).toBe(3);
    expect(adaSatirUzunlugu(5)).toBe(5);
    expect(adaSatirUzunlugu(30)).toBe(4);
    expect(adaYerlesimi(120).genislik).toBe(adaYerlesimi(30).genislik);
    expect(adaYerlesimi(120).yukseklik).toBeGreaterThan(adaYerlesimi(30).yukseklik);
  });
});

describe("yumusakYol", () => {
  const p = adaYerlesimi(6).noktalar;
  it("her ardışık çift için bir parça üretir", () => {
    expect(yumusakYol(p).split("M").filter(Boolean)).toHaveLength(p.length - 1);
    expect(yumusakYol(p, 2, 4).split("M").filter(Boolean)).toHaveLength(2);
    expect(yumusakYol(p, 3, 3)).toBe("");
    expect(yumusakYol([])).toBe("");
  });
  it("yolu ikiye bölmek eğriyi değiştirmez", () => {
    expect(`${yumusakYol(p, 0, 3)} ${yumusakYol(p, 3)}`).toBe(yumusakYol(p));
  });
});

describe("adaKarma", () => {
  it("deterministiktir", () => {
    expect(adaKarma(7)).toBe(adaKarma(7));
    for (const mod of [2, 3, 4]) expect(new Set(Array.from({ length: 24 }, (_, i) => adaKarma(i) % mod)).size).toBe(mod);   // süs/bulut/taş seçimi hep aynı çıkmaz
  });
});

import { adaSusler, adaZenginlik, ilerlemeRengi, karistir, yolDarbeleri } from "./ada";

describe("ilerlemeye göre zenginlik", () => {
  it("başlangıç 0, bitiş 1; aşama sayısından bağımsız olarak düzgün artar", () => {
    for (const n of [0, 1, 6, 10, 40, 200]) {
      expect(adaZenginlik(0, n)).toBe(0);
      expect(adaZenginlik(n + 1, n)).toBe(1);
      let onceki = -1;
      for (let i = 0; i <= n + 1; i++) { const r = adaZenginlik(i, n); expect(r).toBeGreaterThan(onceki); onceki = r; }
    }
  });
  it("efekt miktarı yalnızca oranla artar (hiçbir zaman azalmaz); başlangıç sade, bitiş en zengin", () => {
    const a = adaSusler(0), z = adaSusler(1);
    expect(a.elmas).toBe(0); expect(a.parilti).toBe(0); expect(a.tabanKristal).toBe(0); expect(a.isin).toBe(false);
    expect(z.elmas).toBe(3); expect(z.parilti).toBe(5); expect(z.tabanKristal).toBe(2); expect(z.isin).toBe(true);
    let o = adaSusler(0);
    for (let r = 0; r <= 1.0001; r += 0.05) {
      const s = adaSusler(Math.min(1, r));
      expect(s.elmas).toBeGreaterThanOrEqual(o.elmas); expect(s.parilti).toBeGreaterThanOrEqual(o.parilti); expect(s.tabanKristal).toBeGreaterThanOrEqual(o.tabanKristal);
      o = s;
    }
  });
  it("renkler camgöbeğinden altına geçer", () => {
    expect(ilerlemeRengi(0)).toBe("#67e8f9"); expect(ilerlemeRengi(1)).toBe("#ffd666");
    expect(karistir("#000000", "#ffffff", 0.5)).toBe("#808080");
  });
  it("yol uzadıkça enerji noktası artar, sayı sınırlıdır", () => {
    const k = yolDarbeleri(adaYerlesimi(3).noktalar), u = yolDarbeleri(adaYerlesimi(200).noktalar);
    expect(u.sayi).toBeGreaterThanOrEqual(k.sayi); expect(u.sayi).toBeLessThanOrEqual(8); expect(k.sayi).toBeGreaterThanOrEqual(2);
    expect(u.sure).toBeGreaterThan(k.sure);
  });
});

describe("genişliğe göre satır uzunluğu", () => {
  it("dar ekranda az, geniş ekranda çok ada yan yana; 2–6 aralığında kalır", () => {
    expect(adaSatirTercihi(320)).toBe(2);
    expect(adaSatirTercihi(500)).toBeGreaterThanOrEqual(3);
    expect(adaSatirTercihi(700)).toBeGreaterThanOrEqual(4);
    expect(adaSatirTercihi(5000)).toBe(6);
    expect(adaSatirTercihi(0)).toBe(adaSatirTercihi(700));
    expect(adaSatirTercihi(Number.NaN)).toBe(adaSatirTercihi(700));
    let o = 0;
    for (let g = 200; g <= 3000; g += 100) { const s = adaSatirTercihi(g); expect(s).toBeGreaterThanOrEqual(o); o = s; }
  });
  it("harita her genişlikte en az %55 ölçekle çizilir (yazılar okunur) ve satır sayısı tercihe uyar", () => {
    for (const px of [360, 480, 700, 1000, 1400]) {
      const t = adaSatirTercihi(px);
      for (const n of [2, 8, 30]) {
        const y = adaYerlesimi(n, t);
        expect(y.satirUzunlugu).toBeLessThanOrEqual(t);
        if (px >= 360 && y.satirUzunlugu === t) expect(px / y.genislik).toBeGreaterThan(0.55);
      }
    }
    expect(adaSatirUzunlugu(30, 3)).toBe(3);
    expect(adaSatirUzunlugu(2, 5)).toBe(2);
    expect(adaYerlesimi(30, 2).noktalar).toHaveLength(32);
  });
});
