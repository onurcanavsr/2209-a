import { describe, expect, it } from "vitest";
import { jwtSessionId } from "./jwt";

const SID = "6f1c2a3e-1b2c-4d5e-8f90-123456789abc";
const jeton = (yuk: object) => `x.${btoa(JSON.stringify(yuk)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "")}.y`;

describe("jwtSessionId", () => {
  it("session_id taleğini okur (base64url, dolgusuz)", () => {
    expect(jwtSessionId(jeton({ sub: "u", session_id: SID }))).toBe(SID);
  });
  it("taleği yoksa ya da biçimi bozuksa null döner", () => {
    expect(jwtSessionId(jeton({ sub: "u" }))).toBeNull();
    expect(jwtSessionId(jeton({ session_id: "../../etc/passwd" }))).toBeNull();
    expect(jwtSessionId(jeton({ session_id: 42 }))).toBeNull();
    expect(jwtSessionId("bozuk")).toBeNull();
    expect(jwtSessionId("a.%%%.c")).toBeNull();
    expect(jwtSessionId(null)).toBeNull();
    expect(jwtSessionId(undefined)).toBeNull();
    expect(jwtSessionId("")).toBeNull();
  });
});
