import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  allowedDevOrigins: ["127.0.0.1"],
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
