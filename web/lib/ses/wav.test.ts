import { describe, expect, it } from "vitest";
import { birlestir, ornekle, wavKodla } from "./wav";

describe("wavKodla", () => {
  it("geçerli 16 kHz / 16 bit / mono RIFF başlığı yazar", () => {
    const buf = wavKodla(new Float32Array([0, 0.5, -0.5, 1, -1]), 16000);
    const v = new DataView(buf);
    const yazi = (o: number, n: number) => String.fromCharCode(...Array.from({ length: n }, (_, i) => v.getUint8(o + i)));
    expect(buf.byteLength).toBe(44 + 5 * 2);
    expect([yazi(0, 4), yazi(8, 4), yazi(12, 4), yazi(36, 4)]).toEqual(["RIFF", "WAVE", "fmt ", "data"]);
    expect(v.getUint32(4, true)).toBe(36 + 10);
    expect(v.getUint16(20, true)).toBe(1);        // PCM
    expect(v.getUint16(22, true)).toBe(1);        // mono
    expect(v.getUint32(24, true)).toBe(16000);
    expect(v.getUint16(34, true)).toBe(16);
    expect(v.getUint32(40, true)).toBe(10);
  });
  it("örnekleri 16 bite çevirir ve taşanı kırpar", () => {
    const v = new DataView(wavKodla(new Float32Array([0, 1, -1, 2, -2])));
    expect([0, 1, 2, 3, 4].map((i) => v.getInt16(44 + i * 2, true))).toEqual([0, 32767, -32768, 32767, -32768]);
  });
  it("sunucunun ses imzası kontrolüyle (RIFF....WAVE) uyumludur", () => {
    const b = new Uint8Array(wavKodla(new Float32Array(100)));
    expect(String.fromCharCode(...b.slice(0, 4))).toBe("RIFF");
    expect(String.fromCharCode(...b.slice(8, 12))).toBe("WAVE");
  });
});

describe("ornekle", () => {
  it("48 kHz → 16 kHz: boyut üçte bire iner, değerler ortalamadır", () => {
    const o = ornekle(new Float32Array([0.3, 0.6, 0.9, 1, 1, 1]), 48000);
    expect(o.length).toBe(2);
    expect(o[0]).toBeCloseTo(0.6); expect(o[1]).toBeCloseTo(1);
  });
  it("hedeften düşük ya da eşit hızda olduğu gibi bırakır", () => {
    const g = new Float32Array([1, 2, 3]);
    expect(ornekle(g, 16000)).toBe(g);
    expect(ornekle(g, 8000)).toBe(g);
  });
  it("44,1 kHz gibi tam katı olmayan hızda da çalışır", () => {
    expect(ornekle(new Float32Array(44100), 44100).length).toBe(16000);
  });
});

describe("birlestir", () => {
  it("parçaları sırayla ekler", () => {
    expect(Array.from(birlestir([new Float32Array([1, 2]), new Float32Array([3])]))).toEqual([1, 2, 3]);
  });
});
