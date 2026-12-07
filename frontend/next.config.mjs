/** @type {import('next').NextConfig} */

// Flask backend address (see backend/app.py). Override with BACKEND_URL.
const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:5000"
const uatHost = process.env.DATANARRATOR_UAT_HOST?.trim()
if (uatHost && !/^[a-z0-9-]+\.ngrok-free\.dev$/i.test(uatHost)) {
  throw new Error("DATANARRATOR_UAT_HOST must be the ngrok-free.dev hostname, without a scheme or path.")
}

const nextConfig = {
  ...(uatHost ? { allowedDevOrigins: [uatHost] } : {}),
  typescript: {
    ignoreBuildErrors: false,
  },
  images: {
    unoptimized: true,
  },
  experimental: {
    // AI (Gemini) analysis calls can take a while
    proxyTimeout: 180000,
  },
  // Proxy every /api/* request to the Flask backend so the browser talks to
  // a single origin (no CORS setup needed on the backend).
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${BACKEND_URL}/:path*`,
      },
    ]
  },
}

export default nextConfig
