import Link from "next/link";
import { notFound } from "next/navigation";
import { UnavailableState } from "@/components/states";
import { StatusBadge, TrustBadge } from "@/components/status-badge";
import { getRegistryOverview, getServerDetail } from "@/lib/server/bethy-api";

export const dynamic = "force-dynamic";

const NAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

/**
 * One registry entry: summary plus its health row. Launch arguments
 * and secret values are never shown — `requires_env` and
 * `missing_env` are variable names only.
 */
export default async function RegistryServerPage({
  params,
}: {
  params: Promise<{ name: string }>;
}) {
  const { name } = await params;
  if (!NAME_PATTERN.test(name)) notFound();

  const [detail, overview] = await Promise.all([
    getServerDetail(name),
    getRegistryOverview(),
  ]);
  if (detail.state === "not_found") notFound();

  const health =
    overview.state === "ready"
      ? overview.data.health.servers.find((server) => server.name === name)
      : undefined;

  return (
    <section>
      <p>
        <Link href="/registry">← MCP registry</Link>
      </p>
      <h1 className="mono">{name}</h1>

      {detail.state !== "ready" ? (
        <UnavailableState reason={detail.reason} />
      ) : (
        <>
          {detail.data.description ? (
            <p className="lede">{detail.data.description}</p>
          ) : null}
          <section className="panel">
            <h2>Entry</h2>
            <dl className="detail">
              <dt>Status</dt>
              <dd>
                {health ? (
                  <StatusBadge status={health.status} />
                ) : (
                  <span className="badge badge-unknown">unknown</span>
                )}
              </dd>
              <dt>Enabled</dt>
              <dd>{detail.data.enabled ? "yes" : "no"}</dd>
              <dt>Trust</dt>
              <dd>
                <TrustBadge trust={detail.data.trust} />
              </dd>
              <dt>Transport</dt>
              <dd className="mono">{detail.data.transport}</dd>
              <dt>Command</dt>
              <dd className="mono">{detail.data.command ?? "—"}</dd>
              <dt>Source</dt>
              <dd>{detail.data.source ?? "—"}</dd>
              <dt>Tools</dt>
              <dd>
                {detail.data.tools.length ? detail.data.tools.join(", ") : "—"}
              </dd>
              <dt>Requires env (names)</dt>
              <dd className="mono">
                {detail.data.requiresEnv.length
                  ? detail.data.requiresEnv.join(", ")
                  : "—"}
              </dd>
            </dl>
          </section>

          {health ? (
            <section className="panel">
              <h2>Health</h2>
              <dl className="detail">
                <dt>Command exists</dt>
                <dd>{health.commandExists ? "yes" : "no"}</dd>
                <dt>Command executable</dt>
                <dd>{health.commandExecutable ? "yes" : "no"}</dd>
                <dt>Missing env (names)</dt>
                <dd className="mono">
                  {health.missingEnv.length ? health.missingEnv.join(", ") : "—"}
                </dd>
                <dt>Issues</dt>
                <dd>{health.issues.length ? health.issues.join("; ") : "none"}</dd>
              </dl>
              {health.missingEnv.length ? (
                <p className="muted">
                  Set the named variables in the environment that launches
                  this server; values are never entered or shown in the
                  dashboard.
                </p>
              ) : null}
            </section>
          ) : null}

          <p className="muted">
            To change this entry:{" "}
            <span className="mono">
              .venv/bin/bethy-registry enable|disable {name}
            </span>{" "}
            or{" "}
            <span className="mono">
              .venv/bin/bethy-registry trust {name} local|untrusted
            </span>
            .
          </p>
        </>
      )}
    </section>
  );
}
