import Link from "next/link";
import {
  EmptyRegistryState,
  RegistryErrorState,
  UnavailableState,
} from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { SystemPanel } from "@/components/system-panel";
import {
  getRegistryOverview,
  getSystemStatus,
} from "@/lib/server/bethy-api";

export const dynamic = "force-dynamic";

/**
 * Status / health view. Server-rendered from the loopback API on
 * every request; when the API or registry is unhealthy the page says
 * so explicitly instead of failing.
 */
export default async function HomePage() {
  const [result, system] = await Promise.all([
    getRegistryOverview(),
    getSystemStatus(),
  ]);

  return (
    <section>
      <h1>BETHY status</h1>
      <p className="lede">
        Local health of the MCP registry and the BETHY components on this
        machine. This panel only reads — it launches nothing and shows no
        secret values.
      </p>

      {result.state !== "ready" ? (
        <UnavailableState reason={result.reason} />
      ) : (
        <>
          {!result.data.ok && result.data.error ? (
            <RegistryErrorState message={result.data.error.message} />
          ) : null}

          <div className="card-grid" aria-label="Registry counts">
            <div className="card">
              <div className="card-label">Registry</div>
              <div className="card-value">
                <StatusBadge status={result.data.health.status} />
              </div>
            </div>
            <div className="card">
              <div className="card-label">Servers</div>
              <div className="card-value">{result.data.health.counts.total}</div>
            </div>
            <div className="card">
              <div className="card-label">OK</div>
              <div className="card-value">{result.data.health.counts.ok}</div>
            </div>
            <div className="card">
              <div className="card-label">Degraded</div>
              <div className="card-value">
                {result.data.health.counts.degraded}
              </div>
            </div>
            <div className="card">
              <div className="card-label">Disabled</div>
              <div className="card-value">
                {result.data.health.counts.disabled}
              </div>
            </div>
            <div className="card">
              <div className="card-label">Errors</div>
              <div className="card-value">{result.data.health.counts.error}</div>
            </div>
          </div>

          <section className="panel">
            <h2>Catalog file</h2>
            <dl className="detail">
              <dt>Registry present</dt>
              <dd>{result.data.health.registryPresent ? "yes" : "no"}</dd>
              <dt>Live file valid</dt>
              <dd>{result.data.health.liveFileValid ? "yes" : "no"}</dd>
              <dt>Backup</dt>
              <dd>
                {result.data.health.backupPresent
                  ? result.data.health.backupValid
                    ? "present and valid (last-known-good)"
                    : "present but invalid"
                  : "none yet"}
              </dd>
              <dt>Recovered from backup</dt>
              <dd>{result.data.health.recoveredFromBackup ? "yes" : "no"}</dd>
              <dt>Schema validation</dt>
              <dd>
                {result.data.validation.valid
                  ? "valid"
                  : `invalid: ${result.data.validation.issues.join("; ")}`}
              </dd>
            </dl>
            {result.data.health.recoveredFromBackup ? (
              <p className="muted">
                The live registry was missing or corrupt and was recovered
                from the last-known-good backup. Check the catalog, then run{" "}
                <span className="mono">.venv/bin/bethy-registry validate</span>.
              </p>
            ) : null}
          </section>

          {result.data.health.counts.total === 0 ? (
            <EmptyRegistryState />
          ) : (
            <p>
              <Link href="/registry">Browse the MCP registry →</Link>
            </p>
          )}
        </>
      )}

      <SystemPanel result={system} />
    </section>
  );
}
