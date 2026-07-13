// @ts-check
import { defineConfig } from 'astro/config';
import node from '@astrojs/node';
import react from '@astrojs/react';

// https://astro.build/config
export default defineConfig({
  output: 'server',
  adapter: node({ mode: 'standalone' }),
  integrations: [react()],
  // Dev server runs in a container reachable by other services via its DNS name
  // (e.g. http://astro-ui:4321). Vite blocks unknown Host headers by default;
  // allow any host for the local dev server.
  vite: { server: { allowedHosts: true } },
});
