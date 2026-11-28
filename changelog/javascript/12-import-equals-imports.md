# import-equals-imports

**What crg does wrong:** tree-sitter puts the module of TypeScript's `import =` inside an `import_require_clause`, and crg reads a module only from a string straight under the import statement, so the import gets no edge.

**What the rule does:** gives it the edge crg gives `import * as x from 'm'`, made by crg's own reader, `type_only` for `import type x = require('m')`. Tagged `extra["fork_rule"] = "import-equals-imports"`.

**Code:** `code_review_graph/rules/javascript/import_equals.py`
**Tests:** `tests/test_import_equals_require_imports_its_module.py`

## Results

Measured 2026-11-27. Each cell is commit 12 → commit 13 (rules 1–12), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Import** — counts IMPORTS_FROM edges from JS/TS files, paired by file and line with `js-ref/imports.mjs`.

| repo | right | crg missed | crg invented | import-equals missed |
|---|---|---|---|---|
| crm-prototype | 248 → 248 | 3 → 3 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 146 → 146 | 0 → 0 | 0 → 0 | 0 → 0 |
| vue-element-admin | 177 → 177 | 2 → 2 | 0 → 0 | 0 → 0 |
| ghost | 34,200 → 34,203 | 324 → 321 | 0 → 0 | 3 → 0 |
| twenty | 202,401 → 202,401 | 73 → 73 | 0 → 0 | 0 → 0 |

- Function, Test, Class, Constant: unchanged from commit 12.
- Import right against crg 2.4.0: crm-prototype 248 → 248, nestjs-realworld-example-app 141 → 146, vue-element-admin 168 → 177, ghost 33,341 → 34,203, twenty 199,459 → 202,401.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- None known.

## History

- 2026-11-27: added.
