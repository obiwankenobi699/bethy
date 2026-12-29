import { getSystemStatus } from "@/lib/server/bethy-api";
import {
  forbiddenHostResponse,
  hostIsLoopback,
  jsonNoStore,
} from "@/lib/server/request-guard";

export const dynamic = "force-dynamic";

/**
 * GET /api/system — component configuration state for local tooling.
 * Booleans and site names only; read-only, loopback-Host only.
 */
export async function GET(request: Request): Promise<Response> {
  if (!hostIsLoopback(request.headers.get("host"))) {
    return forbiddenHostResponse();
  }
  const result = await getSystemStatus();
  if (result.state !== "ready") {
    return jsonNoStore(
      {
        ok: false,
        error: { code: "api_unavailable", message: result.reason },
      },
      502,
    );
  }
  return jsonNoStore(result.data);
}
