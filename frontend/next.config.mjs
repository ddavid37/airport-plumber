import path from "node:path";
import { fileURLToPath } from "node:url";

// In development, /api/* goes to the FastAPI backend (uvicorn on :8000).
const API = process.env.API_URL || "http://127.0.0.1:8000";

export default {
  turbopack: { root: path.dirname(fileURLToPath(import.meta.url)) },
  // Agent answers can take 30+ s on free models (tool rounds + retries).
  experimental: { proxyTimeout: 180_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};
