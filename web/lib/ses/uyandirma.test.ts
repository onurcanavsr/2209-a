import { describe, expect, it } from "vitest";
import { uyandirmaEslesir } from "./uyandirma";

describe("uyandirmaEslesir", () => {
  it.each([
    "Hey asistan", "hey asistan.", "Hey, Asistan!", "HEY ASİSTAN", "hay asistan", "hey asistanım", "hey asistant",
    "heyasistan", "ey asistan", "hey assistant", "Hey Assistant!", "tamam hey asistan koyu tema",
    "Hey Asistan.", "Hey, asistan?", "Hey asistan, ekran çok parlak",
  ])("“%s” uyandırır", (m) => {
    expect(uyandirmaEslesir(m).eslesti).toBe(true);
  });

  it.each([
    "asistan", "koyu tema", "özetle", "heyecan verici bir asistan", "bu bir asistan değil", "", "hey",
  ])("“%s” uyandırmaz", (m) => {
    expect(uyandirmaEslesir(m).eslesti).toBe(false);
  });

  it("uyandırmadan sonraki kısmı (komutu) ayırır", () => {
    expect(uyandirmaEslesir("Hey asistan, koyu tema").kalan).toBe("koyu tema");
    expect(uyandirmaEslesir("hey asistan").kalan).toBe("");
  });
});
