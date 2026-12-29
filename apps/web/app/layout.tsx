import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "BETHY local dashboard",
  description:
    "Local-first status and MCP registry views for BETHY. Runs on this machine only.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <header className="site-header">
          <Link className="brand" href="/">
            BETHY
          </Link>
          <nav aria-label="Dashboard">
            <Link href="/">Status</Link>
            <Link href="/registry">MCP registry</Link>
            <Link href="/memory">Memory</Link>
          </nav>
          <span className="local-badge">local only · 127.0.0.1</span>
        </header>
        <main className="page" id="main">{children}</main>
        <footer className="site-footer">
          Observer panel only — the WhatsApp message path does not depend on
          this UI, and no secret values are shown here.
        </footer>
      </body>
    </html>
  );
}
