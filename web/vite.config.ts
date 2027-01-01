import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const URL_TEXT = /https?:\/\/[^\s)]+/g;

function stripCatalogStrings(value: unknown): unknown {
  if (typeof value === 'string') return value.replace(URL_TEXT, '').trim();
  if (Array.isArray(value)) return value.map(stripCatalogStrings);
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value)) {
      if (key === 'source_urls' || key === 'source') continue;
      out[key] = stripCatalogStrings(item);
    }
    return out;
  }
  return value;
}

/** Keep catalog source URLs out of the bundle: the bench never fetches them. */
function moduleCatalogPlugin() {
  return {
    name: 'kassiter-module-catalog',
    enforce: 'pre' as const,
    transform(code: string, id: string) {
      if (!id.includes('/server/kassiter_server/modules/') || !id.endsWith('.json')) {
        return null;
      }
      const cleaned = stripCatalogStrings(JSON.parse(code)) as Record<string, unknown>;
      return { code: JSON.stringify(cleaned), map: null };
    },
  };
}

export default defineConfig({
  plugins: [moduleCatalogPlugin(), react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8768',
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    target: 'es2022',
  },
});
