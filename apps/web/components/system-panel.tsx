import type { ApiResult, SystemStatus } from "@/lib/types";

function yesNo(value: boolean): string {
  return value ? "yes" : "no";
}

/**
 * Component configuration panel for the status page.
 *
 * Everything shown is a boolean or a site name from the sanitised
 * system payload. "Configured" means the local settings/files are in
 * place on this machine; the dashboard probes no service and launches
 * nothing, so it never claims a component is currently running.
 */
export function SystemPanel({ result }: { result: ApiResult<SystemStatus> }) {
  if (result.state !== "ready") {
    return (
      <section className="panel" aria-labelledby="system-heading">
        <h2 id="system-heading">System</h2>
        <p className="muted">
          System status is unavailable: {result.reason}
        </p>
      </section>
    );
  }
  const system = result.data;
  return (
    <section className="panel" aria-labelledby="system-heading">
      <h2 id="system-heading">System</h2>
      <p className="muted">
        What is set up on this machine. Configured means settings are in
        place — this panel does not check whether a service is running.
      </p>
      <dl className="detail">
        <dt>Attendance sites</dt>
        <dd>
          {!system.sites.configured
            ? "not configured (no sites file)"
            : !system.sites.valid
              ? `needs attention: ${system.sites.error ?? "sites file is invalid"}`
              : system.sites.count === 0
                ? "configured, but no sites defined"
                : `${system.sites.count} configured: ${system.sites.names.join(", ")}`}
        </dd>
        <dt>Rust router</dt>
        <dd>
          policy file {yesNo(system.router.policyPresent)} · binary{" "}
          {system.router.binaryPresent
            ? system.router.binaryExecutable
              ? "present and executable"
              : "present but not executable"
            : "missing (run setup to build it)"}
        </dd>
        <dt>Personal bridge</dt>
        <dd>
          {system.bridge.configured
            ? "configured (owner, bridge database, loopback URL)"
            : `not fully configured (owner ${yesNo(system.bridge.ownerConfigured)}, bridge database ${yesNo(system.bridge.databasePresent)}, loopback URL ${yesNo(system.bridge.urlLoopback)})`}
        </dd>
        <dt>WhatsApp Cloud API</dt>
        <dd>
          {system.whatsappCloud.configured
            ? "configured"
            : "not fully configured"}
        </dd>
        <dt>Local storage</dt>
        <dd>
          data directory {yesNo(system.storage.dataDirPresent)} · database{" "}
          {system.storage.databasePresent
            ? "present"
            : "not created yet"}
        </dd>
      </dl>
    </section>
  );
}
