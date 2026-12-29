import { describe, expect, it } from "vitest";
import {
  normalizeOverview,
  normalizeServerSummary,
} from "@/lib/server/bethy-api";

describe("normalizeServerSummary", () => {
  it("maps snake_case and drops unknown/secret-shaped fields", () => {
    const summary = normalizeServerSummary({
      name: "mine",
      command: "/bin/true",
      transport: "stdio",
      enabled: true,
      trust: "local",
      requires_env: ["OPENAI_API_KEY"],
      tools: ["recall_memory"],
      description: null,
      source: null,
      args: ["--api-key", "should-never-cross"],
      env: { OPENAI_API_KEY: "should-never-cross" },
      secret_key: "should-never-cross",
    });
    expect(summary).toEqual({
      name: "mine",
      command: "/bin/true",
      transport: "stdio",
      enabled: true,
      trust: "local",
      requiresEnv: ["OPENAI_API_KEY"],
      tools: ["recall_memory"],
      description: null,
      source: null,
    });
    expect(JSON.stringify(summary)).not.toContain("should-never-cross");
  });

  it("rejects nameless entries and defaults unknown trust to untrusted", () => {
    expect(normalizeServerSummary({ command: "/bin/true" })).toBeNull();
    expect(normalizeServerSummary(null)).toBeNull();
    expect(normalizeServerSummary({ name: "x", trust: "root" })?.trust).toBe(
      "untrusted",
    );
  });
});

describe("normalizeOverview", () => {
  it("rebuilds health/servers and drops path fields", () => {
    const overview = normalizeOverview({
      ok: true,
      health: {
        status: "degraded",
        registry_path: "/home/owner/data/mcp_registry.json",
        registry_present: true,
        live_file_valid: true,
        backup_present: true,
        backup_valid: true,
        recovered_from_backup: false,
        counts: { total: 1, ok: 0, degraded: 1, disabled: 0, error: 0 },
        servers: [
          {
            name: "mine",
            status: "degraded",
            transport: "stdio",
            command: "/bin/true",
            command_exists: true,
            command_executable: true,
            enabled: true,
            trust: "local",
            requires_env: ["OPENAI_API_KEY"],
            missing_env: ["OPENAI_API_KEY"],
            issues: [],
          },
        ],
      },
      validation: { path: "/home/owner/x", present: true, valid: true, issues: [] },
      servers: [{ name: "mine", command: "/bin/true", trust: "local" }],
      count: 99,
      error: null,
    });
    expect(overview?.count).toBe(1); // recomputed, not trusted
    expect(overview?.health.servers[0].missingEnv).toEqual(["OPENAI_API_KEY"]);
    expect(JSON.stringify(overview)).not.toContain("/home/owner");
  });

  it("returns null for malformed payloads instead of throwing", () => {
    expect(normalizeOverview(null)).toBeNull();
    expect(normalizeOverview({ ok: true })).toBeNull();
    expect(normalizeOverview("nope")).toBeNull();
  });

  it("keeps structured registry errors for the degraded view", () => {
    const overview = normalizeOverview({
      ok: false,
      error: { code: "registry_error", message: "corrupt" },
      health: { status: "error", counts: {}, servers: [] },
      validation: { present: true, valid: false, issues: ["bad json"] },
      servers: [],
    });
    expect(overview?.ok).toBe(false);
    expect(overview?.error).toEqual({
      code: "registry_error",
      message: "corrupt",
    });
    expect(overview?.validation.issues).toEqual(["bad json"]);
  });
});
