import Link from "next/link";
import {
  EmptyMemoryState,
  MemoryErrorState,
  NoMemoryMatchesState,
  UnavailableState,
} from "@/components/states";
import { getMemoryOverview } from "@/lib/server/bethy-api";

export const dynamic = "force-dynamic";

/** Mirrors MAX_MEMORY_QUERY_CHARS in bethy/ui_status.py. */
const MAX_QUERY_CHARS = 200;

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/**
 * Memory recall view. Read-only: notes the owner explicitly saved
 * with `remember`, searchable with the same every-term-must-match
 * semantics as WhatsApp `recall`. Remember/forget stay on WhatsApp;
 * nothing here can add or delete a note.
 */
export default async function MemoryPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const params = await searchParams;
  const raw = Array.isArray(params.q) ? params.q[0] : params.q;
  const query = (raw ?? "").trim();
  const queryTooLong = query.length > MAX_QUERY_CHARS;
  const result = queryTooLong ? null : await getMemoryOverview(query);

  return (
    <section>
      <h1>Memory</h1>
      <p className="lede">
        Notes you asked BETHY to remember, newest first. This page only
        reads them — add or delete notes from WhatsApp with{" "}
        <span className="mono">remember</span> /{" "}
        <span className="mono">forget</span>.
      </p>

      <form className="filter-form" method="get" action="/memory" role="search">
        <label>
          Search memories
          <input
            type="search"
            name="q"
            defaultValue={queryTooLong ? "" : query}
            placeholder="every word must match"
            maxLength={MAX_QUERY_CHARS}
            aria-describedby={queryTooLong ? "memory-query-error" : undefined}
            aria-invalid={queryTooLong || undefined}
          />
        </label>
        <button type="submit">Search</button>
        {query ? <Link href="/memory">Clear</Link> : null}
      </form>

      {queryTooLong ? (
        <section className="state state-error" role="alert">
          <h2>Search too long</h2>
          <p id="memory-query-error">
            Memory searches are limited to {MAX_QUERY_CHARS} characters.
            Shorten the search and try again — nothing was sent anywhere.
          </p>
        </section>
      ) : result === null || result.state !== "ready" ? (
        <UnavailableState
          reason={
            result?.state === "unavailable"
              ? result.reason
              : "Local API is not reachable."
          }
        />
      ) : !result.data.ok && result.data.error ? (
        <MemoryErrorState message={result.data.error.message} />
      ) : result.data.total === 0 ? (
        <EmptyMemoryState databasePresent={result.data.databasePresent} />
      ) : result.data.count === 0 ? (
        <NoMemoryMatchesState query={query} />
      ) : (
        <>
          <p className="muted" role="status">
            {result.data.count}{" "}
            {result.data.count === 1 ? "note" : "notes"}
            {query ? ` matching “${query}”` : " shown"} ·{" "}
            {result.data.total} saved in total
            {result.data.count < result.data.total && !query
              ? " (newest first)"
              : ""}
          </p>
          <ol className="memory-list">
            {result.data.memories.map((memory) => (
              <li key={memory.id} className="panel memory-note">
                <span className="mono muted">#{memory.id}</span>{" "}
                <span>{memory.note}</span>
                {memory.truncated ? (
                  <span className="muted"> … (truncated for display)</span>
                ) : null}
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}
