# reexport-imports

**What crg does wrong:** crg reads imports only from `import` statements, so a re-export names a module and gets no edge, and a barrel file made of re-exports looks as if it depends on nothing.

**What the rule does:** gives each re-export the edge crg gives `import 'm'` on the same line, made by crg's own reader, `type_only` when only types are re-exported. Tagged `extra["fork_rule"] = "reexport-imports"`. Two crg tests change with it: `test_incremental_reexport_regression.py` (the barrel is now a dependent of the file it re-exports) and `test_server_instructions.py` (a strict xfail that now passes).

**Code:** `code_review_graph/rules/javascript/reexports.py`
**Tests:** `tests/test_export_from_imports_its_module.py`

## Results

Measured 2026-11-27. Each cell is commit 11 → commit 12 (rules 1–11), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Import** — counts IMPORTS_FROM edges from JS/TS files, paired by file and line with `js-ref/imports.mjs`.

| repo | right | crg missed | crg invented | re-exports missed |
|---|---|---|---|---|
| crm-prototype | 248 → 248 | 3 → 3 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 141 → 146 | 5 → 0 | 0 → 0 | 5 → 0 |
| vue-element-admin | 168 → 177 | 11 → 2 | 0 → 0 | 9 → 0 |
| ghost | 33,341 → 34,200 | 1,183 → 324 | 0 → 0 | 860 → 1 |
| twenty | 199,459 → 202,401 | 3,015 → 73 | 0 → 0 | 2,939 → 0 |

- Function, Test, Class, Constant: unchanged from commit 11.
- Import right against crg 2.4.0: crm-prototype 248 → 248, nestjs-realworld-example-app 141 → 146, vue-element-admin 168 → 177, ghost 33,341 → 34,200, twenty 199,459 → 202,401.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- None known.

## History

- 2026-11-27: added.
