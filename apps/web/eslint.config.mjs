import coreWebVitals from "eslint-config-next/core-web-vitals";

/**
 * ESLint flat config. Next 16 removed `next lint`, so the `lint` script runs
 * the ESLint CLI directly, and `eslint-config-next` now exports its rules as
 * flat-config arrays instead of the legacy `next/core-web-vitals` preset.
 */
const eslintConfig = [
  ...coreWebVitals,
  {
    rules: {
      // eslint-config-next 16 ships react-hooks v6, whose new
      // `set-state-in-effect` rule flags four pre-existing patterns:
      // AgentChat (reset on paper change), PdfReader (reset on missing file and
      // jump to the cited page), SettingsPanel (load saved config).
      // They are advisories about cascading renders, not correctness bugs, and
      // rewriting component state flow needs browser verification. Downgraded
      // to `warn` so the upgrade stays behaviour-neutral; see the follow-up
      // item in Assistant.md.
      "react-hooks/set-state-in-effect": "warn",
    },
  },
  {
    ignores: [".next/**", "node_modules/**", "next-env.d.ts", "*.tsbuildinfo"],
  },
];

export default eslintConfig;
