import Link from "next/link";

export default function NotFound() {
  return (
    <section className="state">
      <h2>Not found</h2>
      <p>
        That page or registry entry does not exist.{" "}
        <Link href="/registry">Browse the MCP registry</Link> or{" "}
        <Link href="/">return to status</Link>.
      </p>
    </section>
  );
}
