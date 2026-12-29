/**
 * Route-handler regression tests: the dashboard's own JSON routes
 * must refuse non-loopback Host headers before touching the local
 * API, forward only allowlisted bounded filters, and turn an
 * unreachable API into a structured 502 — never a crash or a proxy
 * of arbitrary query parameters.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import { GET as memoryGET } from "@/app/api/memory/route";
import { GET as registryGET } from "@/app/api/registry/route";
import { GET as serverGET } from "@/app/api/registry/[name]/route";
import { GET as statusGET } from "@/app/api/status/route";
import { GET as systemGET } from "@/app/api/system/route";

const OVERVIEW = {
  ok: true,
  health: {
    status: "ok",
    registry_present: true,
    live_file_valid: true,
    backup_present: true,
    backup_valid: true,
    recovered_from_backup: false,
    counts: { total: 1, ok: 1, degraded: 0, disabled: 0, error: 0 },
    servers: [],
    error: null,
    registry_path: "/private/data/mcp_registry.json",
  },
  validation: { present: true, valid: true, issues: [] },
  servers: [
    {
      name: "mine",
      command: "/bin/true",
      args: ["--root", "/private/path"],
      transport: "stdio",
      enabled: true,
      trust: "local",
      requires_env: ["OPENAI_API_KEY"],
      tools: ["recall_memory"],
    },
  ],
  count: 1,
  error: null,
};

function request(path: string, host = "127.0.0.1:3100"): Request {
  return new Request(`http://127.0.0.1:3100${path}`, {
    headers: { host },
  });
}

function mockFetch(payload: unknown, status = 200) {
  const fetchMock = vi.fn(async (_url: string) =>
    Response.json(payload, { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("dashboard API routes", () => {
  it("refuse non-loopback hosts without calling the local API", async () => {
    const fetchMock = mockFetch(OVERVIEW);
    for (const handler of [registryGET, statusGET, systemGET, memoryGET]) {
      const response = await handler(
        request("/api/registry", "evil.example.com"),
      );
      expect(response.status).toBe(403);
      const body = await response.json();
      expect(body.error.code).toBe("forbidden_host");
    }
    const detail = await serverGET(request("/api/registry/mine", "evil.example.com"), {
      params: Promise.resolve({ name: "mine" }),
    });
    expect(detail.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("forward only allowlisted, bounded registry filters", async () => {
    const fetchMock = mockFetch(OVERVIEW);
    const response = await registryGET(
      request(
        "/api/registry?q=mine&enabled=true&trust=local&tool=recall_memory" +
          "&requires_env=OPENAI_API_KEY&admin=true&next=https://evil.example.com",
      ),
    );
    expect(response.status).toBe(200);
    const called = new URL(fetchMock.mock.calls[0][0]);
    expect(called.origin).toBe("http://127.0.0.1:8765");
    expect(called.searchParams.get("q")).toBe("mine");
    expect(called.searchParams.get("enabled")).toBe("true");
    expect(called.searchParams.get("trust")).toBe("local");
    expect(called.searchParams.get("admin")).toBeNull();
    expect(called.searchParams.get("next")).toBeNull();
    // Sanitised on the way back: no paths or launch args.
    const text = await response.text();
    expect(text).not.toContain("/private/path");
    expect(text).not.toContain("registry_path");
    expect(response.headers.get("cache-control")).toBe("no-store");
  });

  it("drop invalid filter values instead of forwarding them", async () => {
    const fetchMock = mockFetch(OVERVIEW);
    await registryGET(
      request("/api/registry?enabled=maybe&trust=builtin-ish&q=" + "x".repeat(300)),
    );
    const called = new URL(fetchMock.mock.calls[0][0]);
    expect(called.searchParams.get("enabled")).toBeNull();
    expect(called.searchParams.get("trust")).toBeNull();
    expect(called.searchParams.get("q")).toHaveLength(128);
  });

  it("reject overlong memory queries before calling the API", async () => {
    const fetchMock = mockFetch({ ok: true, memories: [] });
    const response = await memoryGET(
      request(`/api/memory?q=${"x".repeat(201)}`),
    );
    expect(response.status).toBe(400);
    expect((await response.json()).error.code).toBe("invalid_request");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("turn an unreachable local API into a structured 502", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("connect ECONNREFUSED");
      }),
    );
    const response = await statusGET(request("/api/status"));
    expect(response.status).toBe(502);
    const body = await response.json();
    expect(body.ok).toBe(false);
    expect(body.error.code).toBe("api_unavailable");
    expect(body.error.message).toContain("bethy-ui-api");
  });

  it("404s malformed server names without calling the API", async () => {
    const fetchMock = mockFetch(OVERVIEW);
    const response = await serverGET(request("/api/registry/..%2Fetc"), {
      params: Promise.resolve({ name: "../etc" }),
    });
    expect(response.status).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
