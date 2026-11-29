import type { NextConfig } from "next";

// The browser only ever talks to this Next.js app. /api/* is proxied to the
// FastAPI backend, so the session cookie is first-party (same origin) and
// the API never needs CORS.
const API_URL = process.env.MYLO_API_URL ?? "http://127.0.0.1:8001";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
  // Uploaded photos can be up to 15 MB.
  experimental: { proxyClientMaxBodySize: "16mb" },
};

export default nextConfig;
