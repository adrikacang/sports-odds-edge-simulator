import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Hasil build menggantikan isi folder static yang disajikan FastAPI.
export default defineConfig({
  plugins: [react()],
  base: '/static/',
  build: { outDir: '../src/edge_sim/web/static', emptyOutDir: true },
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
});