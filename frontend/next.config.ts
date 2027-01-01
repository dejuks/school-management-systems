import type { NextConfig } from "next";

// The browser only ever talks to this site. Requests to /api are passed on to Django,
// so the session cookie stays first-party and HttpOnly.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // The AI helper may think for longer than the usual 30 seconds.
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  // A short address for posters and cards: /w/0030
  async redirects() {
    return [{ source: "/w/:code", destination: "/site?school=:code", permanent: false }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "same-origin" },
        ],
      },
    ];
  },
};

export default config;
