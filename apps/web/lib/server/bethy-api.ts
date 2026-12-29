/**
 * Server-side client for the loopback `bethy-ui-api` service.
 *
 * Boundaries enforced here, in addition to the Python service's own:
 *
 * - Only the validated loopback base URL from `lib/config.ts` is ever
 *   fetched, with a short timeout and `cache: "no-store"` — dashboard
 *   data is live local state, never cached or sent anywhere else.
 * - Responses are re-validated and *rebuilt field by field* into the
 *   `lib/types.ts` shapes. Unknown fields (including anything
 *   secret-shaped a future backend might add by mistake) are dropped,
 *   not forwarded to the browser.
 * - Every failure — API down, timeout, bad config, malformed payload —
 *   becomes `{ state: "unavailable", reason }` so pages render an
 *   explicit degraded state instead of crashing.
 */

import { API_TIMEOUT_MS, ConfigError, apiBaseUrl } from "@/lib/config";
import type {
  ApiResult,
  MemoryNote,
  MemoryOverview,
  RegistryFilters,
  RegistryHealth,
  RegistryOverview,
  RegistryStatus,
  ServerHealth,
  ServerStatus,
  ServerSummary,
  SystemStatus,
  TrustLevel,
} from "@/lib/types";

type JsonRecord = Record<string, unknown>;

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asBool(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function asStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function asCount(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? Math.floor(value)
    : 0;
}

const TRUST_LEVELS: TrustLevel[] = ["builtin", "local", "untrusted"];
const SERVER_STATUSES: ServerStatus[] = ["ok", "degraded", "disabled", "error"];
const REGISTRY_STATUSES: RegistryStatus[] = ["ok", "degraded", "error"];

function asTrust(value: unknown): TrustLevel {
  return TRUST_LEVELS.includes(value as TrustLevel)
    ? (value as TrustLevel)
    : "untrusted";
}

export function normalizeServerSummary(raw: unknown): ServerSummary | null {
  if (!isRecord(raw) || typeof raw.name !== "string" || !raw.name) return null;
  return {
    name: raw.name,
    command: asString(raw.command),
    transport: asString(raw.transport) ?? "stdio",
    enabled: asBool(raw.enabled, true),
    trust: asTrust(raw.trust),
    requiresEnv: asStringList(raw.requires_env),
    tools: asStringList(raw.tools),
    description: asString(raw.description),
    source: asString(raw.source),
  };
}

export function normalizeServerHealth(raw: unknown): ServerHealth | null {
  if (!isRecord(raw) || typeof raw.name !== "string" || !raw.name) return null;
  return {
    name: raw.name,
    status: SERVER_STATUSES.includes(raw.status as ServerStatus)
      ? (raw.status as ServerStatus)
      : "error",
    transport: asString(raw.transport),
    command: asString(raw.command),
    commandExists: asBool(raw.command_exists),
    commandExecutable: asBool(raw.command_executable),
    enabled: asBool(raw.enabled, true),
    trust: asTrust(raw.trust),
    requiresEnv: asStringList(raw.requires_env),
    missingEnv: asStringList(raw.missing_env),
    issues: asStringList(raw.issues),
  };
}

export function normalizeHealth(raw: unknown): RegistryHealth | null {
  if (!isRecord(raw)) return null;
  const counts = isRecord(raw.counts) ? raw.counts : {};
  const servers = Array.isArray(raw.servers)
    ? raw.servers
        .map(normalizeServerHealth)
        .filter((server): server is ServerHealth => server !== null)
    : [];
  return {
    status: REGISTRY_STATUSES.includes(raw.status as RegistryStatus)
      ? (raw.status as RegistryStatus)
      : "error",
    registryPresent: asBool(raw.registry_present),
    liveFileValid: asBool(raw.live_file_valid),
    backupPresent: asBool(raw.backup_present),
    backupValid: asBool(raw.backup_valid),
    recoveredFromBackup: asBool(raw.recovered_from_backup),
    counts: {
      total: asCount(counts.total),
      ok: asCount(counts.ok),
      degraded: asCount(counts.degraded),
      disabled: asCount(counts.disabled),
      error: asCount(counts.error),
    },
    servers,
    error: asString(raw.error),
  };
}

export function normalizeOverview(raw: unknown): RegistryOverview | null {
  if (!isRecord(raw)) return null;
  const health = normalizeHealth(raw.health);
  if (!health) return null;
  const validation = isRecord(raw.validation) ? raw.validation : {};
  const servers = Array.isArray(raw.servers)
    ? raw.servers
        .map(normalizeServerSummary)
        .filter((server): server is ServerSummary => server !== null)
    : [];
  const error =
    isRecord(raw.error) && typeof raw.error.message === "string"
      ? {
          code: asString(raw.error.code) ?? "registry_error",
          message: raw.error.message,
        }
      : null;
  return {
    ok: asBool(raw.ok),
    health,
    validation: {
      present: asBool(validation.present),
      valid: asBool(validation.valid),
      issues: asStringList(validation.issues),
    },
    servers,
    count: servers.length,
    error,
  };
}

async function fetchJson(path: string): Promise<ApiResult<unknown>> {
  let base: string;
  try {
    base = apiBaseUrl();
  } catch (error) {
    return {
      state: "unavailable",
      reason:
        error instanceof ConfigError
          ? error.message
          : "Dashboard API configuration is invalid.",
    };
  }
  try {
    const response = await fetch(`${base}${path}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(API_TIMEOUT_MS),
      headers: { accept: "application/json" },
    });
    const payload: unknown = await response.json().catch(() => null);
    if (payload === null) {
      return {
        state: "unavailable",
        reason: `Local API returned a non-JSON response (HTTP ${response.status}).`,
      };
    }
    return { state: "ready", data: payload };
  } catch {
    return {
      state: "unavailable",
      reason:
        "Local API is not reachable. Start it with `bethy-ui-api` " +
        "(it binds 127.0.0.1 only), then reload this page.",
    };
  }
}

function filterQuery(filters: RegistryFilters): string {
  const params = new URLSearchParams();
  if (filters.query) params.set("q", filters.query);
  if (filters.enabled !== undefined)
    params.set("enabled", String(filters.enabled));
  if (filters.trust) params.set("trust", filters.trust);
  if (filters.tool) params.set("tool", filters.tool);
  if (filters.requiresEnv) params.set("requires_env", filters.requiresEnv);
  const query = params.toString();
  return query ? `?${query}` : "";
}

export async function getRegistryOverview(
  filters: RegistryFilters = {},
): Promise<ApiResult<RegistryOverview>> {
  const result = await fetchJson(`/api/registry${filterQuery(filters)}`);
  if (result.state !== "ready") return result;
  const overview = normalizeOverview(result.data);
  if (!overview) {
    return {
      state: "unavailable",
      reason: "Local API returned an unexpected registry payload.",
    };
  }
  return { state: "ready", data: overview };
}

export type ServerDetailResult =
  | { state: "ready"; data: ServerSummary }
  | { state: "not_found"; name: string }
  | { state: "unavailable"; reason: string };

export async function getServerDetail(
  name: string,
): Promise<ServerDetailResult> {
  const result = await fetchJson(`/api/registry/${encodeURIComponent(name)}`);
  if (result.state !== "ready") return result;
  if (isRecord(result.data) && result.data.ok === false) {
    const code = isRecord(result.data.error)
      ? asString(result.data.error.code)
      : null;
    if (code === "not_found") return { state: "not_found", name };
    return {
      state: "unavailable",
      reason: "Local API could not read that registry entry.",
    };
  }
  const summary = isRecord(result.data)
    ? normalizeServerSummary(result.data.server)
    : null;
  if (!summary) {
    return {
      state: "unavailable",
      reason: "Local API returned an unexpected server payload.",
    };
  }
  return { state: "ready", data: summary };
}


export function normalizeMemory(raw: unknown): MemoryOverview | null {
  if (!isRecord(raw)) return null;
  const memories: MemoryNote[] = Array.isArray(raw.memories)
    ? raw.memories.flatMap((item) =>
        isRecord(item) &&
        typeof item.id === "number" &&
        typeof item.note === "string"
          ? [
              {
                id: Math.floor(item.id),
                note: item.note,
                truncated: asBool(item.truncated),
              },
            ]
          : [],
      )
    : [];
  const error =
    isRecord(raw.error) && typeof raw.error.message === "string"
      ? {
          code: asString(raw.error.code) ?? "memory_unavailable",
          message: raw.error.message,
        }
      : null;
  return {
    ok: asBool(raw.ok),
    query: asString(raw.query) ?? "",
    databasePresent: asBool(raw.database_present),
    total: asCount(raw.total),
    count: memories.length,
    memories,
    error,
  };
}

export async function getMemoryOverview(
  query = "",
): Promise<ApiResult<MemoryOverview>> {
  const suffix = query ? `?q=${encodeURIComponent(query)}` : "";
  const result = await fetchJson(`/api/memory${suffix}`);
  if (result.state !== "ready") return result;
  const memory = normalizeMemory(result.data);
  if (!memory) {
    return {
      state: "unavailable",
      reason: "Local API returned an unexpected memory payload.",
    };
  }
  return { state: "ready", data: memory };
}

export function normalizeSystem(raw: unknown): SystemStatus | null {
  if (!isRecord(raw)) return null;
  const sites = isRecord(raw.sites) ? raw.sites : {};
  const router = isRecord(raw.router) ? raw.router : {};
  const bridge = isRecord(raw.bridge) ? raw.bridge : {};
  const whatsappCloud = isRecord(raw.whatsapp_cloud) ? raw.whatsapp_cloud : {};
  const storage = isRecord(raw.storage) ? raw.storage : {};
  // Rebuilt field by field like every other payload: a future backend
  // field (path, URL, number) cannot leak through by being added.
  return {
    ok: asBool(raw.ok),
    sites: {
      configured: asBool(sites.configured),
      valid: asBool(sites.valid, true),
      count: asCount(sites.count),
      names: asStringList(sites.names),
      error: asString(sites.error),
    },
    router: {
      policyPresent: asBool(router.policy_present),
      binaryPresent: asBool(router.binary_present),
      binaryExecutable: asBool(router.binary_executable),
    },
    bridge: {
      ownerConfigured: asBool(bridge.owner_configured),
      databasePresent: asBool(bridge.database_present),
      urlLoopback: asBool(bridge.url_loopback),
      configured: asBool(bridge.configured),
    },
    whatsappCloud: {
      ownerConfigured: asBool(whatsappCloud.owner_configured),
      configured: asBool(whatsappCloud.configured),
    },
    storage: {
      dataDirPresent: asBool(storage.data_dir_present),
      databasePresent: asBool(storage.database_present),
    },
  };
}

export async function getSystemStatus(): Promise<ApiResult<SystemStatus>> {
  const result = await fetchJson("/api/system");
  if (result.state !== "ready") return result;
  const system = normalizeSystem(result.data);
  if (!system) {
    return {
      state: "unavailable",
      reason: "Local API returned an unexpected system payload.",
    };
  }
  return { state: "ready", data: system };
}
