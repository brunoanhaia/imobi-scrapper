import js from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import importX from 'eslint-plugin-import-x';

const tsFiles = ['**/*.{ts,tsx}'];
const withFiles = (config) => ({ ...config, files: tsFiles });

export default [
  {
    ignores: ['dist/**', 'node_modules/**', '../src/imovel/web/dist/**'],
    linterOptions: { reportUnusedDisableDirectives: 'off' },
  },
  {
    ...js.configs.recommended,
    files: ['**/*.{js,mjs,cjs}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: globals.node,
    },
  },
  ...tseslint.configs.recommendedTypeChecked.map(withFiles),
  withFiles(reactHooks.configs.flat.recommended),
  withFiles(importX.flatConfigs.recommended),
  withFiles(importX.flatConfigs.typescript),
  {
    files: tsFiles,
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: globals.browser,
      parser: tseslint.parser,
      parserOptions: {
        projectService: {
          allowDefaultProject: ['vite.config.ts'],
        },
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_' },
      ],
      // React Compiler rules are intentionally off for this imperative SPA;
      // hooks core rules (rules-of-hooks/exhaustive-deps) stay enabled.
      'react-hooks/set-state-in-effect': 'off',
      'react-hooks/refs': 'off',
      'react-hooks/immutability': 'off',
    },
  },
];
