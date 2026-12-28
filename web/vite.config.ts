import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The agent the dev and preview servers proxy to. The Host header is left
// untouched so the agent's Origin check (same host and port) still passes.
const agent = process.env.ICEDECK_AGENT ?? 'http://127.0.0.1:8765';
const proxy = { '/api': { target: agent }, '/ws': { target: agent, ws: true } };

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', proxy },
  preview: { host: '127.0.0.1', proxy },
  build: { target: 'es2022' },
  test: { include: ['src/test/**/*.test.ts'] },
});
