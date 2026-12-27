import { type NextRequest, NextResponse } from "next/server";

const TILES = "https://tiles.openfreemap.org https://s3.amazonaws.com https://gibs.earthdata.nasa.gov";
// Providers whose published media the browser loads directly. Extra hosts for approved sources: CSP_MEDIA_HOSTS.
const MEDIA = `https://wzmedia.dot.ca.gov https://s3-eu-west-1.amazonaws.com ${process.env.CSP_MEDIA_HOSTS ?? ""}`.trim();

export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV === "development";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    `img-src 'self' blob: data: ${TILES} ${MEDIA}`,
    `media-src 'self' blob: ${MEDIA}`,
    `connect-src 'self' ${TILES} ${MEDIA}${dev ? " ws:" : ""}`,
    "font-src 'self'",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  response.headers.set("Permissions-Policy", "geolocation=(self), camera=(), microphone=()");
  return response;
}

export const config = { matcher: ["/((?!api|_next/static|_next/image|vendor|icon.svg).*)"] };
