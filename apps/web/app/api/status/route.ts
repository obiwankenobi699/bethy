import { getRegistryOverview } from "@/lib/server/bethy-api";
import {
  forbiddenHostResponse,
  hostIsLoopback,
  jsonNoStore,
} from "@/lib/server/request-guard";

export const dynamic = "force-dynamic";

/**
 * GET /api/status — registry health summary for local tooling.
 * Read-only, loopback-Host only, and rebuilt from the sanitised
 * client payload, so it can never forward secrets or local paths.
 */
export async function GET(request: Request): Promise<Response> {
  if (!hostIsLoopback(request.headers.get("host"))) {
    return forbiddenHostResponse();
  }
  const result = await getRegistryOverview();
  if (result.state !== "ready") {
    return jsonNoStore(
      {
        ok: false,
        error: { code: "api_unavailable", message: result.reason },
      },
      502,
    );
  }
  const { health, validation } = result.data;
  return jsonNoStore({
    ok: result.data.ok,
    registryStatus: health.status,
    counts: health.counts,
    registryPresent: health.registryPresent,
    liveFileValid: health.liveFileValid,
    backupValid: health.backupValid,
    recoveredFromBackup: health.recoveredFromBackup,
    validationValid: validation.valid,
    error: result.data.error,
  });
}
