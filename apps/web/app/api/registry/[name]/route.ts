import { getServerDetail } from "@/lib/server/bethy-api";
import {
  forbiddenHostResponse,
  hostIsLoopback,
  jsonNoStore,
} from "@/lib/server/request-guard";

export const dynamic = "force-dynamic";

/** Registry names are strict identifiers; anything else is a 404. */
const NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

/** GET /api/registry/:name — one sanitised server summary. */
export async function GET(
  request: Request,
  context: { params: Promise<{ name: string }> },
): Promise<Response> {
  if (!hostIsLoopback(request.headers.get("host"))) {
    return forbiddenHostResponse();
  }
  const { name } = await context.params;
  if (!NAME_PATTERN.test(name)) {
    return jsonNoStore(
      {
        ok: false,
        error: { code: "not_found", message: "server is not registered" },
      },
      404,
    );
  }
  const result = await getServerDetail(name);
  if (result.state === "not_found") {
    return jsonNoStore(
      {
        ok: false,
        error: {
          code: "not_found",
          message: `server '${name}' is not registered`,
        },
      },
      404,
    );
  }
  if (result.state !== "ready") {
    return jsonNoStore(
      {
        ok: false,
        error: { code: "api_unavailable", message: result.reason },
      },
      502,
    );
  }
  return jsonNoStore({ ok: true, server: result.data });
}
