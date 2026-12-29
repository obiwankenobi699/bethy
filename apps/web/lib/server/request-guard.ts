/**
 * Loopback guard for the dashboard's own API routes.
 *
 * The dev/start scripts bind 127.0.0.1, but binding alone does not
 * stop DNS rebinding: a public page can resolve its hostname to
 * 127.0.0.1 and talk to local services from the owner's browser.
 * Checking the Host header against loopback names closes that hole
 * for the JSON routes (the Python API applies the same check).
 */

import { isLoopbackHostname } from "@/lib/config";

export function hostIsLoopback(hostHeader: string | null): boolean {
  if (!hostHeader) return false;
  const host = hostHeader.trim().toLowerCase();
  if (host.startsWith("[")) {
    const end = host.indexOf("]");
    if (end === -1) return false;
    return isLoopbackHostname(host.slice(1, end));
  }
  return isLoopbackHostname(host.split(":", 1)[0]);
}

export function forbiddenHostResponse(): Response {
  return Response.json(
    {
      ok: false,
      error: {
        code: "forbidden_host",
        message: "BETHY dashboard only answers loopback hosts",
      },
    },
    { status: 403, headers: { "cache-control": "no-store" } },
  );
}

export function jsonNoStore(body: unknown, status = 200): Response {
  return Response.json(body, {
    status,
    headers: { "cache-control": "no-store" },
  });
}
