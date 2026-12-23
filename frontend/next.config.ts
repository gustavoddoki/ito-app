import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: process.env.ITO_WALLET_DEMO === "1" ? "export" : "standalone"
};

export default nextConfig;

