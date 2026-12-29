import Link from "next/link";

/**
 * Fallback states. Every dashboard panel renders one of these instead
 * of a spinner-forever or a crash: API down, empty catalog, no filter
 * matches, or a registry that needs the owner's attention.
 */

export function UnavailableState({ reason }: { reason: string }) {
  return (
    <section className="state state-error" role="alert">
      <h2>Local API unavailable</h2>
      <p>{reason}</p>
      <p>
        The WhatsApp path is unaffected — this dashboard is only an
        observer. Start the API with{" "}
        <span className="mono">.venv/bin/bethy-ui-api</span> and reload.
      </p>
    </section>
  );
}

export function EmptyRegistryState() {
  return (
    <section className="state">
      <h2>No MCP servers registered yet</h2>
      <p>
        Build the catalog with{" "}
        <span className="mono">.venv/bin/bethy-registry sync</span>, or add
        one server with{" "}
        <span className="mono">.venv/bin/bethy-registry add NAME EXECUTABLE</span>
        , then reload this page.
      </p>
    </section>
  );
}

export function NoMatchesState() {
  return (
    <section className="state">
      <h2>No servers match those filters</h2>
      <p>
        Try a shorter search, or <Link href="/registry">clear the filters</Link>{" "}
        to see the whole catalog.
      </p>
    </section>
  );
}

export function RegistryErrorState({ message }: { message: string }) {
  return (
    <section className="state state-error" role="alert">
      <h2>Registry needs attention</h2>
      <p>{message}</p>
      <p>
        Run <span className="mono">.venv/bin/bethy-registry doctor</span> for
        fix hints. Nothing was launched or changed by viewing this page.
      </p>
    </section>
  );
}
