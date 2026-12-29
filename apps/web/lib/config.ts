/**
 * Local-only configuration for the dashboard.
 *
 * The web app talks to exactly one backend: the loopback
 * `bethy-ui-api` service. `BETHY_API_URL` may move the port, but it
 * can never point the dashboard at a LAN or public host — a
 * non-loopback value is a configuration error that the UI surfaces
 * as a degraded state instead of silently proxying to it.
 *
 * This module is server-only by usage (imported from server
 * components and route handlers); no `NEXT_PUBLIC_` variable exists,
 * so nothing here is shipped to the browser.
 */

export const DEFAULT_API_URL = "http://127.0.0.1:8765";
export const API_TIMEOUT_MS = 2500;

const LOOPBACK_HOSTNAMES = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);

export class ConfigError extends Error {
  readonly code = "config_error";
}

export function isLoopbackHostname(hostname: string): boolean {
  const host = hostname.toLowerCase();
  if (LOOPBACK_HOSTNAMES.has(host)) return true;
  // The whole 127.0.0.0/8 block is loopback, but only as a real
  // dotted-quad: "127.999.1.1" is not an address, it is a hostname
  // someone could register, and leading-zero octets are ambiguous
  // (some resolvers read them as octal). Both are refused so this
  // check matches the Python API's ipaddress-based guard.
  const parts = host.split(".");
  if (parts.length !== 4 || parts[0] !== "127") return false;
  return parts.every(
    (part) =>
      /^(0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255,
  );
}

/**
 * Validate a candidate API base URL and return it normalised
 * (no trailing slash). Throws ConfigError with a secret-free message
 * for anything that is not plain HTTP on a loopback host.
 */
export function parseApiUrl(raw: string | undefined): string {
  const value = (raw ?? "").trim() || DEFAULT_API_URL;
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new ConfigError(
      "BETHY_API_URL is not a valid URL; expected something like " +
        DEFAULT_API_URL,
    );
  }
  if (url.protocol !== "http:") {
    throw new ConfigError(
      "BETHY_API_URL must use http:// — the local API is loopback-only " +
        "and does not terminate TLS",
    );
  }
  if (!isLoopbackHostname(url.hostname)) {
    throw new ConfigError(
      "BETHY_API_URL must point at a loopback host (127.0.0.1, " +
        "localhost, or ::1); the dashboard never proxies to a remote API",
    );
  }
  if (url.username || url.password) {
    throw new ConfigError(
      "BETHY_API_URL must not contain credentials; the local API needs none",
    );
  }
  if (url.pathname !== "/" && url.pathname !== "") {
    throw new ConfigError(
      "BETHY_API_URL must be a bare origin with no path, e.g. " +
        DEFAULT_API_URL,
    );
  }
  if (url.search || url.hash) {
    throw new ConfigError("BETHY_API_URL must not contain a query or fragment");
  }
  return url.origin;
}

export function apiBaseUrl(env: NodeJS.ProcessEnv = process.env): string {
  return parseApiUrl(env.BETHY_API_URL);
}
