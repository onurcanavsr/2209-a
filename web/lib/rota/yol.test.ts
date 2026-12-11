import { describe, expect, it } from "vitest";
import { gorevBaglantisi } from "./api";
import { yolNoktalari, yolSvg } from "./yol";

describe("yol noktaları", () => {
  it.each([1, 2, 7, 120, 200])("N=%i için N nokta ve sınırlar içinde", (n) => {
    const { noktalar, H } = yolNoktalari(n);
    expect(noktalar).toHaveLength(n);
    for (const p of noktalar) {
      expect(p.x).toBeGreaterThanOrEqual(40);
      expect(p.x).toBeLessThanOrEqual(600);
      expect(p.y).toBeGreaterThanOrEqual(40);
      expect(p.y).toBeLessThanOrEqual(H);
    }
  });
  it("sınır dışı N kırpılır; noktalar benzersiz", () => {
    expect(yolNoktalari(0).noktalar).toHaveLength(1);
    expect(yolNoktalari(999).noktalar).toHaveLength(200);
    const s = new Set(yolNoktalari(120).noktalar.map((p) => `${p.x},${p.y}`));
    expect(s.size).toBe(120);
  });
  it("yılan düzeni: satır sonunda yön değişir (komşu noktalar aynı sütunda)", () => {
    const { noktalar } = yolNoktalari(10, 640, 5);
    expect(noktalar[4].x).toBe(noktalar[5].x);
  });
  it("svg yolu M ile başlar", () => {
    expect(yolSvg(yolNoktalari(7).noktalar).startsWith("M")).toBe(true);
    expect(yolSvg([])).toBe("");
  });
});

describe("görev bağlantıları", () => {
  it("araca göre ekran ve rota/görev parametreleri", () => {
    expect(gorevBaglantisi({ id: "g1", tool: "cards", params: {} }, "r1", "d1")).toBe("/belge/d1?b=kartlar&rota=r1&gorev=g1");
    expect(gorevBaglantisi({ id: "g2", tool: "qa", params: {} }, "r1", "d1")).toContain("b=soru");
    expect(gorevBaglantisi({ id: "g3", tool: "review", params: {} }, "r1", "d1")).toBe("/rota/r1?tekrar=1&gorev=g3");
    expect(gorevBaglantisi({ id: "g4", tool: "assessment", params: { kind: "retention", offset_days: 7 } }, "r1", "d1"))
      .toBe("/rota/r1?olcum=retention&gun=7&gorev=g4");
  });
});
