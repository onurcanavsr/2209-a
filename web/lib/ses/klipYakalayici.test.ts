import { describe, expect, it } from "vitest";
import { HizSiniri, KlipYakalayici } from "./klipYakalayici";

const MS = 85;
const parca = (genlik: number) => new Float32Array(4096).fill(genlik);
const SESSIZ = 0.001, SES = 0.2;

function kur() {
  const klipler: { adet: number; ms: number }[] = [];
  const y = new KlipYakalayici((k, ms) => klipler.push({ adet: k.length, ms }));
  const ver = (genlik: number, kez: number) => { for (let i = 0; i < kez; i++) y.besle(parca(genlik), MS); };
  return { y, klipler, ver };
}

describe("KlipYakalayici", () => {
  it("sessizlikte hiçbir şey göndermez", () => {
    const { klipler, ver } = kur();
    ver(SESSIZ, 200);
    expect(klipler).toEqual([]);
  });

  it("uyandırma uzunluğunda konuşmayı (≈1 sn) tek klip olarak verir; ön ses de klipte olur", () => {
    const { klipler, ver } = kur();
    ver(SESSIZ, 20);
    ver(SES, 12);          // ≈1 sn konuşma
    ver(SESSIZ, 12);       // sessizlik → klip biter
    expect(klipler).toHaveLength(1);
    expect(klipler[0].ms).toBeGreaterThanOrEqual(1000);
    expect(klipler[0].adet).toBeGreaterThan(12);   // konuşma + ön ses + sessizlik kuyruğu
  });

  it("çok kısa tıkırtıyı (tek parça) ve 350 ms'den kısa sesi göndermez", () => {
    const { klipler, ver } = kur();
    ver(SESSIZ, 20); ver(SES, 1); ver(SESSIZ, 20);
    ver(SES, 3); ver(SESSIZ, 20);   // 3 parça ≈ 255 ms < 350
    expect(klipler).toEqual([]);
  });

  it("uzun konuşmayı (sohbet, TV) hiç göndermez; sessizlikten sonra yeniden hazırdır", () => {
    const { klipler, ver } = kur();
    ver(SESSIZ, 20);
    ver(SES, 100);          // ≈8,5 sn sürekli konuşma
    ver(SESSIZ, 15);
    expect(klipler).toEqual([]);
    ver(SES, 12); ver(SESSIZ, 12);   // sonra gelen kısa konuşma yine yakalanır
    expect(klipler).toHaveLength(1);
  });

  it("kalıcı gürültü zamanla ortam sayılır (sonsuza dek 'uzun konuşma' kalmaz)", () => {
    const { klipler, ver } = kur();
    ver(SESSIZ, 20);
    ver(0.05, 400);         // yeni vantilatör sesi: önce konuşma sanılır
    ver(0.05, 400);         // uyum sağlandıktan sonra eşik üstüne çıkmaz
    ver(0.05, 20); ver(0.5, 12); ver(0.05, 12);   // vantilatör üstünde net bir konuşma yakalanır
    expect(klipler.length).toBeGreaterThanOrEqual(1);
  });

  it("sifirla() yarım kalan konuşmayı atar (sesli yanıt kendini duymasın)", () => {
    const { y, klipler, ver } = kur();
    ver(SESSIZ, 20); ver(SES, 6);
    y.sifirla();
    ver(SESSIZ, 20);
    expect(klipler).toEqual([]);
  });
});

describe("HizSiniri", () => {
  it("dakikada en çok n izin verir; pencere geçince yeniden açılır", () => {
    const h = new HizSiniri(3, 60_000);
    expect([0, 1000, 2000, 3000].map((t) => h.izinVar(t))).toEqual([true, true, true, false]);
    expect(h.izinVar(61_000)).toBe(true);
  });
});
