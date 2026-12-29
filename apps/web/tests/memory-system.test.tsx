import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  EmptyMemoryState,
  MemoryErrorState,
  NoMemoryMatchesState,
} from "@/components/states";
import { SystemPanel } from "@/components/system-panel";
import {
  normalizeMemory,
  normalizeSystem,
} from "@/lib/server/bethy-api";

describe("normalizeMemory", () => {
  it("rebuilds notes and drops unknown fields", () => {
    const memory = normalizeMemory({
      ok: true,
      query: "blue",
      database_present: true,
      total: 3,
      count: 1,
      memories: [
        {
          id: 7,
          note: "passport in the blue folder",
          truncated: false,
          created_at: "2026-12-29",
          secret_key: "should-never-cross",
        },
        { id: "bad", note: 42 },
      ],
      error: null,
      database_path: "/home/owner/data/bethy.sqlite3",
    });
    expect(memory).toEqual({
      ok: true,
      query: "blue",
      databasePresent: true,
      total: 3,
      count: 1,
      memories: [
        { id: 7, note: "passport in the blue folder", truncated: false },
      ],
      error: null,
    });
    expect(JSON.stringify(memory)).not.toContain("should-never-cross");
    expect(JSON.stringify(memory)).not.toContain("/home/owner");
  });

  it("keeps the structured error state and rejects non-objects", () => {
    expect(normalizeMemory(null)).toBeNull();
    const memory = normalizeMemory({
      ok: false,
      database_present: true,
      total: 0,
      memories: [],
      error: { code: "memory_unavailable", message: "could not be read" },
    });
    expect(memory?.error).toEqual({
      code: "memory_unavailable",
      message: "could not be read",
    });
  });
});

describe("normalizeSystem", () => {
  it("keeps booleans and site names, drops values and paths", () => {
    const system = normalizeSystem({
      ok: true,
      sites: {
        configured: true,
        valid: true,
        count: 1,
        names: ["college"],
        error: null,
        login_url: "https://portal.example.edu/login",
      },
      router: {
        policy_present: true,
        binary_present: false,
        binary_executable: false,
        binary_path: "/home/owner/router/bethy-router",
      },
      bridge: {
        owner_configured: true,
        database_present: true,
        url_loopback: true,
        configured: true,
        allowed_number: "919999999999",
        bridge_url: "http://127.0.0.1:8080",
      },
      whatsapp_cloud: { owner_configured: true, configured: false },
      storage: { data_dir_present: true, database_present: true },
      error: null,
    });
    expect(system?.sites.names).toEqual(["college"]);
    expect(system?.bridge.configured).toBe(true);
    const dumped = JSON.stringify(system);
    expect(dumped).not.toContain("portal.example.edu");
    expect(dumped).not.toContain("919999999999");
    expect(dumped).not.toContain("/home/owner");
    expect(normalizeSystem("nope")).toBeNull();
  });
});

describe("memory and system states", () => {
  it("empty memory distinguishes missing database from no notes", () => {
    expect(
      renderToStaticMarkup(<EmptyMemoryState databasePresent={false} />),
    ).toContain("has not created its local database yet");
    expect(
      renderToStaticMarkup(<EmptyMemoryState databasePresent />),
    ).toContain("holds no notes");
  });

  it("no-match and error states explain the fix without side effects", () => {
    expect(
      renderToStaticMarkup(<NoMemoryMatchesState query="blue march" />),
    ).toContain("Every word in the search must appear");
    const html = renderToStaticMarkup(
      <MemoryErrorState message="could not be read" />,
    );
    expect(html).toContain("could not be read");
    expect(html).toContain("Do not delete the");
  });

  it("system panel renders configured state and unavailable fallback", () => {
    const ready = renderToStaticMarkup(
      <SystemPanel
        result={{
          state: "ready",
          data: {
            ok: true,
            sites: {
              configured: true,
              valid: true,
              count: 1,
              names: ["college"],
              error: null,
            },
            router: {
              policyPresent: true,
              binaryPresent: false,
              binaryExecutable: false,
            },
            bridge: {
              ownerConfigured: false,
              databasePresent: false,
              urlLoopback: true,
              configured: false,
            },
            whatsappCloud: { ownerConfigured: false, configured: false },
            storage: { dataDirPresent: false, databasePresent: false },
          },
        }}
      />,
    );
    expect(ready).toContain("1 configured: college");
    expect(ready).toContain("missing (run setup to build it)");
    expect(ready).toContain("does not check whether a service is running");
    const down = renderToStaticMarkup(
      <SystemPanel
        result={{ state: "unavailable", reason: "Local API is down." }}
      />,
    );
    expect(down).toContain("System status is unavailable");
  });
});
