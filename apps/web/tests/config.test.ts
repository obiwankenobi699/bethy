import { describe, expect, it } from "vitest";
import { ConfigError, isLoopbackHostname, parseApiUrl } from "@/lib/config";

describe("parseApiUrl", () => {
  it("defaults to the loopback API", () => {
    expect(parseApiUrl(undefined)).toBe("http://127.0.0.1:8765");
    expect(parseApiUrl("")).toBe("http://127.0.0.1:8765");
  });

  it("accepts loopback spellings and other ports", () => {
    expect(parseApiUrl("http://localhost:9000/")).toBe("http://localhost:9000");
    expect(parseApiUrl("http://[::1]:8765")).toBe("http://[::1]:8765");
    expect(parseApiUrl("http://127.0.0.2:8765")).toBe("http://127.0.0.2:8765");
  });

  it("refuses non-loopback hosts", () => {
    expect(() => parseApiUrl("http://192.168.1.10:8765")).toThrow(ConfigError);
    expect(() => parseApiUrl("http://example.com:8765")).toThrow(/loopback/);
    expect(() => parseApiUrl("http://0.0.0.0:8765")).toThrow(ConfigError);
  });

  it("refuses credentials, paths, queries, and https", () => {
    expect(() => parseApiUrl("http://user:pass@127.0.0.1:8765")).toThrow(
      /credentials/,
    );
    expect(() => parseApiUrl("http://127.0.0.1:8765/api")).toThrow(/path/);
    expect(() => parseApiUrl("http://127.0.0.1:8765/?x=1")).toThrow(ConfigError);
    expect(() => parseApiUrl("https://127.0.0.1:8765")).toThrow(/http/);
    expect(() => parseApiUrl("not a url")).toThrow(ConfigError);
  });
});

describe("isLoopbackHostname", () => {
  it("accepts the 127.0.0.0/8 block as real dotted-quads", () => {
    expect(isLoopbackHostname("127.0.0.1")).toBe(true);
    expect(isLoopbackHostname("127.255.0.9")).toBe(true);
    expect(isLoopbackHostname("localhost")).toBe(true);
    expect(isLoopbackHostname("::1")).toBe(true);
  });

  it("rejects lookalike hostnames and ambiguous octets", () => {
    expect(isLoopbackHostname("127.999.1.1")).toBe(false);
    expect(isLoopbackHostname("127.0.0.256")).toBe(false);
    expect(isLoopbackHostname("127.00.0.1")).toBe(false);
    expect(isLoopbackHostname("127.0.0.1.evil.example.com")).toBe(false);
    expect(isLoopbackHostname("localhost.evil.example.com")).toBe(false);
    expect(isLoopbackHostname("128.0.0.1")).toBe(false);
  });
});
