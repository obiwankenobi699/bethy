import { describe, expect, it } from "vitest";
import { hostIsLoopback } from "@/lib/server/request-guard";

describe("hostIsLoopback", () => {
  it("accepts loopback hosts with and without ports", () => {
    expect(hostIsLoopback("127.0.0.1:3100")).toBe(true);
    expect(hostIsLoopback("localhost:3100")).toBe(true);
    expect(hostIsLoopback("[::1]:3100")).toBe(true);
    expect(hostIsLoopback("127.0.0.1")).toBe(true);
  });

  it("rejects public, LAN, and missing hosts (DNS rebinding)", () => {
    expect(hostIsLoopback("evil.example.com")).toBe(false);
    expect(hostIsLoopback("192.168.1.10:3100")).toBe(false);
    expect(hostIsLoopback("0.0.0.0:3100")).toBe(false);
    expect(hostIsLoopback(null)).toBe(false);
    expect(hostIsLoopback("")).toBe(false);
    expect(hostIsLoopback("[::1")).toBe(false);
    expect(hostIsLoopback("127.999.1.1:3100")).toBe(false);
    expect(hostIsLoopback("evil@localhost:3100")).toBe(false);
    expect(hostIsLoopback("localhost@evil.example.com")).toBe(false);
  });
});
