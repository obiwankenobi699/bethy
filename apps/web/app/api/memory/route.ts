import { getMemoryOverview } from "@/lib/server/bethy-api";
import {
  forbiddenHostResponse,
  hostIsLoopback,
  jsonNoStore,
} from "@/lib/server/request-guard";

export const dynamic = "force-dynamic";

/** Mirrors MAX_MEMORY_QUERY_CHARS in bethy/ui_status.py. */
const MAX_QUERY_CHARS = 200;

/**
 * GET /api/memory?q= — bounded memory recall for local tooling.
 * Read-only and loopback-Host only; the payload is rebuilt by the
 * sanitising client, so only id/note/truncated can cross.
 */
export async function GET(request: Request): Promise<Response> {
  if (!hostIsLoopback(request.headers.get("host"))) {
    return forbiddenHostResponse();
  }
  const query = (new URL(request.url).searchParams.get("q") ?? "").trim();
  if (query.length > MAX_QUERY_CHARS) {
    return jsonNoStore(
      {
        ok: false,
        error: {
          code: "invalid_request",
          message: `memory query is too long (max ${MAX_QUERY_CHARS} characters)`,
        },
      },
      400,
    );
  }
  const result = await getMemoryOverview(query);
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
