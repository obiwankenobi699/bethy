import { getRegistryOverview } from "@/lib/server/bethy-api";
import {
  forbiddenHostResponse,
  hostIsLoopback,
  jsonNoStore,
} from "@/lib/server/request-guard";
import type { RegistryFilters, TrustLevel } from "@/lib/types";

export const dynamic = "force-dynamic";

const TRUST_LEVELS: TrustLevel[] = ["builtin", "local", "untrusted"];

/**
 * Allowlisted filter parsing: only known parameters with bounded
 * values are forwarded to the local API. Anything else is ignored,
 * never proxied verbatim.
 */
function parseFilters(url: URL): RegistryFilters {
  const filters: RegistryFilters = {};
  const query = url.searchParams.get("q")?.trim().slice(0, 128);
  if (query) filters.query = query;
  const enabled = url.searchParams.get("enabled");
  if (enabled === "true") filters.enabled = true;
  if (enabled === "false") filters.enabled = false;
  const trust = url.searchParams.get("trust");
  if (trust && TRUST_LEVELS.includes(trust as TrustLevel)) {
    filters.trust = trust as TrustLevel;
  }
  const tool = url.searchParams.get("tool")?.trim().slice(0, 128);
  if (tool) filters.tool = tool;
  const requiresEnv = url.searchParams
    .get("requires_env")
    ?.trim()
    .slice(0, 128);
  if (requiresEnv) filters.requiresEnv = requiresEnv;
  return filters;
}

/** GET /api/registry — sanitised registry overview (read-only). */
export async function GET(request: Request): Promise<Response> {
  if (!hostIsLoopback(request.headers.get("host"))) {
    return forbiddenHostResponse();
  }
  const result = await getRegistryOverview(parseFilters(new URL(request.url)));
  if (result.state !== "ready") {
    return jsonNoStore(
      {
        ok: false,
        error: { code: "api_unavailable", message: result.reason },
        servers: [],
        count: 0,
      },
      502,
    );
  }
  return jsonNoStore(result.data);
}
