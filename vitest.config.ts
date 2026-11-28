import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: [
      {
        find: /^@admin\/(.*)$/,
        replacement: fileURLToPath(
          new URL('./frontend/apps/admin/src/$1', import.meta.url),
        ),
      },
      {
        find: /^@chat\/(.*)$/,
        replacement: fileURLToPath(
          new URL('./frontend/apps/chat/src/$1', import.meta.url),
        ),
      },
      {
        find: /^@enterprise-rag\/(.+)$/,
        replacement: fileURLToPath(
          new URL('./frontend/packages/$1/src', import.meta.url),
        ),
      },
    ],
  },
  test: {
    include: ['frontend/**/*.test.{ts,tsx}'],
    exclude: ['**/_backup/**', '**/node_modules/**'],
    environment: 'jsdom',
    // Large component libraries make one worker per CPU expensive on CI runners.
    maxWorkers: 2,
    setupFiles: ['./frontend/tests/setup.ts'],
    restoreMocks: true,
  },
});
