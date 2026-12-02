import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  logging: { incomingRequests: false },
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
};

export default nextConfig;
