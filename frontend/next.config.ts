import type { NextConfig } from "next";
const config: NextConfig = {
  // Vercel makes its own output. Everywhere else the app is served from the standalone build
  // (frontend/Dockerfile and npm run start).
  ...(process.env.VERCEL ? {} : {output: "standalone" as const}),
  // BACKEND_URL is read when the app is built, not when it runs: changing it needs a new build.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.BACKEND_URL || "http://127.0.0.1:8000"}/api/:path*` }];
  },
};
export default config;
