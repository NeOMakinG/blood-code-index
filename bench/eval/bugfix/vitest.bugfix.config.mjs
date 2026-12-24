// Minimal vitest config for the zod bugfix tasks. Plain object (no imports) so it
// can live outside the repo; paths resolve against the repo root (cwd).
const src = `${process.cwd()}/packages/zod/src`;
export default {
  resolve: {
    alias: [
      { find: /^zod\/v4\/core$/, replacement: `${src}/v4/core/index.ts` },
      { find: /^zod\/v4\/mini$/, replacement: `${src}/v4/mini/index.ts` },
      { find: /^zod\/v4\/locales$/, replacement: `${src}/v4/locales/index.ts` },
      { find: /^zod\/v4$/, replacement: `${src}/v4/index.ts` },
      { find: /^zod\/v3$/, replacement: `${src}/v3/index.ts` },
      { find: /^zod$/, replacement: `${src}/index.ts` },
    ],
  },
  test: { include: ["packages/zod/src/**/*.test.ts"], typecheck: { enabled: false } },
};
