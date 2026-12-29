import js from "@eslint/js";
import globals from "globals";

export default [
  { ignores: ["dist/", "test-results/"] },
  js.configs.recommended,
  { languageOptions: { globals: globals.node } },
  { files: ["src/ui/*.js", "e2e/*.js"], languageOptions: { globals: globals.browser } },
  { files: ["src/ui/*.cjs"], languageOptions: { sourceType: "commonjs", globals: globals.node } },
];
