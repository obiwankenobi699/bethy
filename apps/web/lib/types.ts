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
