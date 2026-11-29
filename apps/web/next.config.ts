import type { NextConfig } from "next";

// The browser only ever talks to this Next.js app. /api/* is proxied to the
// FastAPI backend, so the session cookie is first-party (same origin) and
// the API never needs CORS.
//
// Rewrites are fixed at build time: set MYLO_API_URL when running
// `next build` (the Dockerfile takes it as a build argument).
const API_URL = process.env.MYLO_API_URL ?? "http://127.0.0.1:8001";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  // Photo upload uses the file picker / native camera, not getUserMedia.
  { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
];

const nextConfig: NextConfig = {
  // Self-contained server in .next/standalone, for the Docker image.
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
  async headers() {
    const headers = [...securityHeaders];
    if (process.env.NODE_ENV === "production") {
      headers.push({ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" });
    }
    return [{ source: "/:path*", headers }];
  },
  // Uploaded photos can be up to 15 MB.
  experimental: { proxyClientMaxBodySize: "16mb" },
};

export default nextConfig;
