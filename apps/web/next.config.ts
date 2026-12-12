import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  allowedDevOrigins: ["127.0.0.1", "10.*.*.*", "192.168.*.*", "*.trycloudflare.com"],   // the RECLAIM phone app on the same Wi-Fi, or through a test tunnel
  devIndicators: false,   // the floating "N" badge covered the RECLAIM bottom bar on phones
  distDir: process.env.NEXAHORECA_E2E === "1" ? ".next-e2e" : ".next",
  /* config options here */
  transpilePackages: ["@nexahoreca/shared", "@nexahoreca/api-client"],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
