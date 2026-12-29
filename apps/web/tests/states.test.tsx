import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  EmptyRegistryState,
  NoMatchesState,
  RegistryErrorState,
  UnavailableState,
} from "@/components/states";
import { StatusBadge } from "@/components/status-badge";

describe("fallback states", () => {
  it("unavailable state names the fix and reassures the message path", () => {
    const html = renderToStaticMarkup(
      <UnavailableState reason="Local API is not reachable." />,
    );
    expect(html).toContain("Local API unavailable");
    expect(html).toContain("bethy-ui-api");
    expect(html).toContain("WhatsApp path is unaffected");
  });

  it("empty and no-match states are distinct", () => {
    expect(renderToStaticMarkup(<EmptyRegistryState />)).toContain(
      "bethy-registry sync",
    );
    expect(renderToStaticMarkup(<NoMatchesState />)).toContain(
      "clear the filters",
    );
  });

  it("registry error state points at doctor and promises no side effects", () => {
    const html = renderToStaticMarkup(
      <RegistryErrorState message="corrupt catalog" />,
    );
    expect(html).toContain("corrupt catalog");
    expect(html).toContain("bethy-registry doctor");
    expect(html).toContain("Nothing was launched");
  });

  it("status badge renders its label and class", () => {
    const html = renderToStaticMarkup(<StatusBadge status="degraded" />);
    expect(html).toContain("badge-degraded");
    expect(html).toContain("degraded");
  });
});
