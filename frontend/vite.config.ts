import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/* The app always calls the API at a relative /api path, so the browser sees
   one origin and a cookie is first-party rather than third-party. In
   production Vercel rewrites /api to the backend (frontend/vercel.json); here
   the dev server does the same thing, so there is one code path and no
   VITE_API_URL to forget.

   Set VITE_API_URL to call a backend directly, as the Netlify build still
   does while it is being served. */
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.VITE_DEV_API ?? "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
