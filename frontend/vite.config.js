import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Sub-path the app is served from. Default '/', e.g. behind nginx at /lampo/:
//   VITE_BASE=/lampo/ npm run build        (PowerShell: $env:VITE_BASE='/lampo/'; npm run build)
const base = process.env.VITE_BASE || '/'

// In development (npm run dev) API calls are proxied to FastAPI on port 8000.
export default defineConfig({
  base,
  plugins: [vue()],
  server: {
    proxy: { [`${base}api`]: { target: 'http://127.0.0.1:8000', rewrite: (p) => p.replace(base, '/') } },
  },
})
