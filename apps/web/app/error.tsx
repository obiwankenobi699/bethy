"use client";

import Link from "next/link";

/**
 * Last-resort error boundary. Expected local failures (API down,
 * corrupt registry) are rendered as states by the pages themselves;
 * this catches only unexpected rendering bugs, and shows no stack
 * traces or configuration values.
 */
export default function DashboardError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <section className="state state-error" role="alert">
      <h2>Dashboard hit an unexpected error</h2>
      <p>
        BETHY itself is unaffected — this panel is only an observer. Try
        again, or check that <span className="mono">bethy-ui-api</span> is
        running on 127.0.0.1.
      </p>
      <p>
        <button type="button" onClick={reset}>
          Retry
        </button>{" "}
        <Link href="/">Back to status</Link>
      </p>
    </section>
  );
}
