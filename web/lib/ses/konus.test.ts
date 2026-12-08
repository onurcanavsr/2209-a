import { describe, expect, it } from "vitest";
import { parcala } from "./konus";

describe("parcala", () => {
  it("kısa metni tek parça bırakır, Markdown işaretlerini temizler", () => {
    expect(parcala("**Anlaşıldı:** `koyu` tema.")).toEqual(["Anlaşıldı: koyu tema."]);
  });
  it("cümle sınırlarında parçalar; hiçbir parça sınırı aşmaz", () => {
    const metin = Array.from({ length: 12 }, (_, i) => `Bu, ${i + 1}. cümledir ve biraz uzun tutuldu.`).join(" ");
    const p = parcala(metin, 100);
    expect(p.length).toBeGreaterThan(3);
    expect(p.every((x) => x.length <= 100)).toBe(true);
    expect(p.join(" ")).toBe(metin);
  });
  it("noktalamasız çok uzun cümleyi sözcük sınırından böler", () => {
    const p = parcala("kelime ".repeat(200).trim(), 100);
    expect(p.every((x) => x.length <= 100 && !x.startsWith(" "))).toBe(true);
    expect(p.join(" ").split(" ")).toHaveLength(200);
  });
  it("boş metinde parça yok", () => {
    expect(parcala("  ** ")).toEqual([]);
  });
});
