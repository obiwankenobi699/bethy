import type { RegistryStatus, ServerStatus } from "@/lib/types";

const LABELS: Record<ServerStatus | RegistryStatus, string> = {
  ok: "ok",
  degraded: "degraded",
  disabled: "disabled",
  error: "error",
};

export function StatusBadge({
  status,
}: {
  status: ServerStatus | RegistryStatus;
}) {
  return <span className={`badge badge-${status}`}>{LABELS[status]}</span>;
}

export function TrustBadge({ trust }: { trust: string }) {
  return <span className="badge badge-unknown">{trust}</span>;
}
