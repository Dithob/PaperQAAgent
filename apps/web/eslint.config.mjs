import coreWebVitals from "eslint-config-next/core-web-vitals";

/**
 * ESLint flat config. Next 16 removed `next lint`, so the `lint` script runs
 * the ESLint CLI directly, and `eslint-config-next` now exports its rules as
 * flat-config arrays instead of the legacy `next/core-web-vitals` preset.
 */
const eslintConfig = [
  ...coreWebVitals,
  {
    ignores: [".next/**", "node_modules/**", "next-env.d.ts", "*.tsbuildinfo"],
  },
];

export default eslintConfig;
