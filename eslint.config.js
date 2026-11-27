import js from '@eslint/js';
import globals from 'globals';
import importX from 'eslint-plugin-import-x';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import tseslint from 'typescript-eslint';
import { defineConfig, globalIgnores } from 'eslint/config';

// Restrict package-root imports via `paths` (exact) and subpaths via `patterns`
// (minimatch glob). Grouping keeps the message consistent across both.
const forbidImports = (packages, globs = []) => [
  'error',
  {
    paths: packages.map((name) => ({
      name,
      message: 'Use the owning workspace package and its public exports.',
    })),
    patterns: [...packages.map((name) => `${name}/**`), ...globs].map(
      (group) => ({
        group: [group],
        message: 'Use the owning workspace package and its public exports.',
      }),
    ),
  },
];

const FRAMEWORK_PACKAGES = [
  'react',
  'react-dom',
  'react-router',
  'react-router-dom',
  'antd',
  'axios',
];

export default defineConfig([
  globalIgnores(['**/dist/**', '**/node_modules/**']),
  {
    files: ['**/*.{js,mjs}'],
    extends: [js.configs.recommended],
    languageOptions: { globals: globals.node },
  },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
    ],
    plugins: { 'import-x': importX },
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules: {
      'import-x/no-duplicates': 'error',
      'import-x/order': [
        'error',
        {
          groups: [
            'builtin',
            'external',
            'internal',
            'parent',
            'sibling',
            'index',
          ],
          pathGroups: [
            { pattern: '@enterprise-rag/**', group: 'internal' },
            { pattern: '@admin/**', group: 'internal' },
            { pattern: '@chat/**', group: 'internal' },
          ],
          pathGroupsExcludedImportTypes: ['builtin'],
          'newlines-between': 'always',
          alphabetize: { order: 'asc', caseInsensitive: true },
        },
      ],
    },
  },
  {
    files: ['frontend/apps/*/src/**/*.{ts,tsx}'],
    extends: [reactRefresh.configs.vite],
  },
  {
    files: ['frontend/apps/chat/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': forbidImports(
        ['@enterprise-rag/admin'],
        ['**/apps/admin/**', '**/admin/src/**', '**/packages/*/src/**'],
      ),
    },
  },
  {
    files: ['frontend/apps/admin/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': forbidImports(
        ['@enterprise-rag/chat'],
        ['**/apps/chat/**', '**/chat/src/**', '**/packages/*/src/**'],
      ),
    },
  },
  {
    files: ['frontend/packages/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': forbidImports(
        ['@enterprise-rag/chat', '@enterprise-rag/admin'],
        ['**/apps/**'],
      ),
    },
  },
  {
    // Presentational package must not pull in auth, transport, or contract logic.
    files: ['frontend/packages/ui/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': forbidImports([
        '@enterprise-rag/auth',
        '@enterprise-rag/http',
        '@enterprise-rag/api-client',
        '@enterprise-rag/api-contracts',
        '@enterprise-rag/shared',
      ]),
    },
  },
  {
    // Low-level contracts/shared must not depend on upper layers (cycle guard).
    files: [
      'frontend/packages/api-contracts/**/*.{ts,tsx}',
      'frontend/packages/shared/**/*.{ts,tsx}',
    ],
    rules: {
      'no-restricted-imports': forbidImports([
        '@enterprise-rag/auth',
        '@enterprise-rag/ui',
        '@enterprise-rag/api-client',
      ]),
    },
  },
  {
    // ARC-005: transport layer stays free of upper packages, React, router, UI and axios.
    files: [
      'frontend/packages/http/**/*.{ts,tsx}',
      'frontend/packages/event-client/**/*.{ts,tsx}',
    ],
    rules: {
      'no-restricted-imports': forbidImports([
        '@enterprise-rag/auth',
        '@enterprise-rag/ui',
        '@enterprise-rag/api-client',
        ...FRAMEWORK_PACKAGES,
      ]),
    },
  },
  {
    // ARC-007: auth layer owns session/auth only, not UI, router, pages or axios.
    files: ['frontend/packages/auth/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': forbidImports([
        '@enterprise-rag/ui',
        '@enterprise-rag/api-client',
        ...FRAMEWORK_PACKAGES,
      ]),
    },
  },
]);
