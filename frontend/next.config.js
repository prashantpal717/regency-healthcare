/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",

  // Forward /api/* to the FastAPI backend.
  // Docker Compose: backend service is at http://backend:8000 (default).
  // Local dev: set API_URL=http://localhost:8000 in frontend/.env.local
  async rewrites() {
    const apiUrl = process.env.API_URL ?? "http://backend:8000";
    return [
      {
        source: "/api/:path*",
        destination: `${apiUrl}/api/:path*`,
      },
    ];
  },

  images: {
    remotePatterns: [
      { protocol: "https", hostname: "**" },
    ],
  },
};

module.exports = nextConfig;
