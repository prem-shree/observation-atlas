import "@fontsource-variable/instrument-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "maplibre-gl/dist/maplibre-gl.css";
import "./globals.css";
import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";

export const metadata: Metadata = {
  title: "Observation Atlas",
  description: "Public cameras, weather, aircraft, ships and satellites on one map, each with its source and age.",
};
export const viewport: Viewport = { themeColor: "#0b0d0e", width: "device-width", initialScale: 1, viewportFit: "cover" };

export default async function Layout({ children }: { children: React.ReactNode }) {
  await headers(); // rendered per request, so each page carries its own CSP nonce
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
