export default function MemoryLoading() {
  return (
    <section aria-busy="true">
      <h1>Memory</h1>
      <p className="muted" role="status">
        Reading saved notes from the local API…
      </p>
    </section>
  );
}
