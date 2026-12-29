/**
 * Payload types shared by the dashboard pages and API routes.
 *
 * These mirror `bethy/mcp/api.py` summaries after the localhost API
 * service (`bethy/ui_api.py`) has scrubbed filesystem paths. Launch
 * arguments and secret values are absent by construction:
 * `requiresEnv`/`missingEnv` carry variable *names* only.
 */

export type ServerStatus = "ok" | "degraded" | "disabled" | "error";
export type RegistryStatus = "ok" | "degraded" | "error";
export type TrustLevel = "builtin" | "local" | "untrusted";

export interface ServerSummary {
  name: string;
  command: string | null;
  transport: string;
  enabled: boolean;
  trust: TrustLevel;
  requiresEnv: string[];
  tools: string[];
  description: string | null;
  source: string | null;
}

export interface ServerHealth {
  name: string;
  status: ServerStatus;
  transport: string | null;
  command: string | null;
  commandExists: boolean;
  commandExecutable: boolean;
  enabled: boolean;
  trust: TrustLevel;
  requiresEnv: string[];
  missingEnv: string[];
  issues: string[];
}

export interface RegistryHealth {
  status: RegistryStatus;
  registryPresent: boolean;
  liveFileValid: boolean;
  backupPresent: boolean;
  backupValid: boolean;
  recoveredFromBackup: boolean;
  counts: {
    total: number;
    ok: number;
    degraded: number;
    disabled: number;
    error: number;
  };
  servers: ServerHealth[];
  error: string | null;
}

export interface RegistryValidation {
  present: boolean;
  valid: boolean;
  issues: string[];
}

export interface RegistryOverview {
  ok: boolean;
  health: RegistryHealth;
  validation: RegistryValidation;
  servers: ServerSummary[];
  count: number;
  error: { code: string; message: string } | null;
}

/**
 * Result of asking the local API for data. `unavailable` is a normal
 * dashboard state (API not started yet, bad local config, timeout),
 * never an exception the page has to catch.
 */
export type ApiResult<T> =
  | { state: "ready"; data: T }
  | { state: "unavailable"; reason: string };

export interface RegistryFilters {
  query?: string;
  enabled?: boolean;
  trust?: TrustLevel;
  tool?: string;
  requiresEnv?: string;
}

/** One explicit memory note, as shown on the memory page. */
export interface MemoryNote {
  id: number;
  note: string;
  truncated: boolean;
}

/**
 * Memory recall result. `databasePresent: false` means BETHY has not
 * created its database yet — a normal first-run state, distinct from
 * an empty memory list. `total` counts all notes so the UI can tell
 * "nothing saved" from "no matches for this search".
 */
export interface MemoryOverview {
  ok: boolean;
  query: string;
  databasePresent: boolean;
  total: number;
  count: number;
  memories: MemoryNote[];
  error: { code: string; message: string } | null;
}

/**
 * Component configuration state for the status page. Booleans and
 * site names only — no URLs, paths, phone numbers, or secret values
 * exist in this shape. "Configured" means the local settings are in
 * place; it does not probe whether a service is currently running.
 */
export interface SystemStatus {
  ok: boolean;
  sites: {
    configured: boolean;
    valid: boolean;
    count: number;
    names: string[];
    error: string | null;
  };
  router: {
    policyPresent: boolean;
    binaryPresent: boolean;
    binaryExecutable: boolean;
  };
  bridge: {
    ownerConfigured: boolean;
    databasePresent: boolean;
    urlLoopback: boolean;
    configured: boolean;
  };
  whatsappCloud: {
    ownerConfigured: boolean;
    configured: boolean;
  };
  storage: {
    dataDirPresent: boolean;
    databasePresent: boolean;
  };
}
