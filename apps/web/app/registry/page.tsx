import Link from "next/link";
import {
  EmptyRegistryState,
  NoMatchesState,
  RegistryErrorState,
  UnavailableState,
} from "@/components/states";
import { StatusBadge, TrustBadge } from "@/components/status-badge";
import { getRegistryOverview } from "@/lib/server/bethy-api";
import type { RegistryFilters, TrustLevel } from "@/lib/types";

export const dynamic = "force-dynamic";

const TRUST_LEVELS: TrustLevel[] = ["builtin", "local", "untrusted"];

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function parseFilters(params: Record<string, string | string[] | undefined>): {
  filters: RegistryFilters;
  query: string;
  trust: string;
  enabled: string;
} {
  const query = (first(params.q) ?? "").trim().slice(0, 128);
  const trustRaw = first(params.trust) ?? "";
  const enabledRaw = first(params.enabled) ?? "";
  const filters: RegistryFilters = {};
  if (query) filters.query = query;
  if (TRUST_LEVELS.includes(trustRaw as TrustLevel)) {
    filters.trust = trustRaw as TrustLevel;
  }
  if (enabledRaw === "true") filters.enabled = true;
  if (enabledRaw === "false") filters.enabled = false;
  return { filters, query, trust: trustRaw, enabled: enabledRaw };
}

/**
 * MCP registry list. Summaries only: launch arguments are withheld by
 * the API, and `requires_env` shows variable names, never values.
 */
export default async function RegistryPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const { filters, query, trust, enabled } = parseFilters(await searchParams);
  const hasFilters = Object.keys(filters).length > 0;
  const result = await getRegistryOverview(filters);
  const healthByName =
    result.state === "ready"
      ? new Map(result.data.health.servers.map((server) => [server.name, server]))
      : new Map();

  return (
    <section>
      <h1>MCP registry</h1>
      <p className="lede">
        Servers BETHY knows how to launch. Viewing this list launches
        nothing; enable/disable and trust changes stay on the{" "}
        <span className="mono">bethy-registry</span> CLI for now.
      </p>

      <form className="filter-form" method="get" action="/registry">
        <label>
          Search
          <input
            type="search"
            name="q"
            defaultValue={query}
            placeholder="name, description, or tool"
            maxLength={128}
          />
        </label>
        <label>
          Trust
          <select name="trust" defaultValue={trust}>
            <option value="">any</option>
            {TRUST_LEVELS.map((level) => (
              <option key={level} value={level}>
                {level}
              </option>
            ))}
          </select>
        </label>
        <label>
          Enabled
          <select name="enabled" defaultValue={enabled}>
            <option value="">any</option>
            <option value="true">enabled</option>
            <option value="false">disabled</option>
          </select>
        </label>
        <button type="submit">Filter</button>
        {hasFilters ? <Link href="/registry">Clear</Link> : null}
      </form>

      {result.state !== "ready" ? (
        <UnavailableState reason={result.reason} />
      ) : !result.data.ok && result.data.error ? (
        <RegistryErrorState message={result.data.error.message} />
      ) : result.data.count === 0 ? (
        hasFilters ? (
          <NoMatchesState />
        ) : (
          <EmptyRegistryState />
        )
      ) : (
        <>
          <p className="muted">
            {result.data.count}{" "}
            {result.data.count === 1 ? "server" : "servers"}
            {hasFilters ? " matching" : " registered"} · registry{" "}
            <StatusBadge status={result.data.health.status} />
          </p>
          <div
            className="table-scroll"
            role="region"
            aria-label="MCP registry servers"
            tabIndex={0}
          >
            <table className="registry">
              <caption className="sr-only">
                MCP servers registered on this machine, with status, trust,
                command, tools, and required environment variable names
              </caption>
              <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Status</th>
                <th scope="col">Trust</th>
                <th scope="col">Command</th>
                <th scope="col">Tools</th>
                <th scope="col">Requires env (names)</th>
              </tr>
            </thead>
            <tbody>
              {result.data.servers.map((server) => {
                const health = healthByName.get(server.name);
                return (
                  <tr key={server.name}>
                    <td>
                      <Link href={`/registry/${encodeURIComponent(server.name)}`}>
                        {server.name}
                      </Link>
                      {server.description ? (
                        <div className="muted">{server.description}</div>
                      ) : null}
                    </td>
                    <td>
                      {health ? (
                        <StatusBadge status={health.status} />
                      ) : (
                        <span className="badge badge-unknown">unknown</span>
                      )}
                    </td>
                    <td>
                      <TrustBadge trust={server.trust} />
                    </td>
                    <td className="mono">{server.command ?? "—"}</td>
                    <td>{server.tools.length ? server.tools.join(", ") : "—"}</td>
                    <td className="mono">
                      {server.requiresEnv.length
                        ? server.requiresEnv.join(", ")
                        : "—"}
                    </td>
                  </tr>
                );
              })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
