import type { NextConfig } from "next";

const backend = (process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${backend}/api/:path*` },
      { source: "/static/food-images/:path*", destination: `${backend}/static/food-images/:path*` },
    ];
  },
};

export default nextConfig;
