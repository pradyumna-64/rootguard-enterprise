import path from "path";
import { fileURLToPath } from "url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.resolve(__dirname),
  reactStrictMode: true,
  async rewrites() {
    // Only active when explicitly opted into by docker-compose.dev.yml for direct :3000 access
    const devApiOrigin = (process.env.NEXT_DEV_API_ORIGIN || "").trim().replace(/\/+$/, "");
    if (!devApiOrigin) {
      return [];
    }
    return [
      {
        source: "/api/:path*",
        destination: `${devApiOrigin}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
