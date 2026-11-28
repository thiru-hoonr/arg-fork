# minified-bundles

**What crg does wrong:** crg skips `vendor.min.js` before parsing it, but the same bytes committed as `.yarn/releases/yarn-4.18.1.cjs` or `seed-project/index.mjs` are parsed like source: a minifier's one-letter helpers become thousands of Functions, Classes and CALLS edges.

**What the rule does:** keeps only the File node of a file where one line starts at least 100 functions in the syntax tree (the File keeps the hash incremental updates need). It runs last in `RULES`, so it also drops what the rules before it add.

The File node it keeps carries `extra["skipped_reason"] = "minified_bundle"`, so the run report (`fork/run-report`) counts the file as skipped with that reason, as it counts a `.min.js` skipped by an ignore pattern (team decision #8, 2026-11-27).

**Code:** `code_review_graph/rules/javascript/minified_bundles.py`
**Tests:** `tests/test_minified_bundle_keeps_only_its_file_node.py`

## Results

Measured 2026-11-27. Each cell is commit 13 → commit 14 (rules 1–13), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | Functions invented in bundles |
|---|---|---|---|---|
| crm-prototype | 227 → 227 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 51 → 51 | 23 → 23 | 23 → 23 | 0 → 0 |
| vue-element-admin | 286 → 286 | 17 → 17 | 5 → 5 | 0 → 0 |
| ghost | 32,020 → 31,686 | 1,254 → 1,588 | 251 → 251 | 0 → 0 |
| twenty | 85,744 → 59,266 | 4,773 → 31,251 | 1,861 → 1,211 | 650 → 0 |

**Test** — counts JS/TS test blocks (Test nodes named `runner:description@Lnn`), matched with `js-ref/tests.mjs`.

| repo | right | crg missed | crg invented | rule category |
|---|---|---|---|---|
| crm-prototype | 0 → 0 | 0 → 0 | 0 → 0 | — |
| nestjs-realworld-example-app | 4 → 4 | 0 → 0 | 0 → 0 | — |
| vue-element-admin | 32 → 32 | 0 → 0 | 0 → 0 | — |
| ghost | 38,404 → 38,404 | 28 → 28 | 251 → 249 | — |
| twenty | 50,266 → 50,266 | 202 → 202 | 29 → 29 | — |

Categories that moved:
- ghost: invented: inside a committed bundle (any line over 1000 characters): 21 → 19

**Class** — counts JS/TS Class nodes (classes, interfaces, type aliases, enums), matched with `js-ref/classes.mjs`.

| repo | right | crg missed | crg invented | rule category |
|---|---|---|---|---|
| crm-prototype | 6 → 6 | 0 → 0 | 0 → 0 | — |
| nestjs-realworld-example-app | 36 → 36 | 0 → 0 | 0 → 0 | — |
| vue-element-admin | 0 → 0 | 0 → 0 | 0 → 0 | — |
| ghost | 6,156 → 6,156 | 14 → 14 | 0 → 0 | — |
| twenty | 24,020 → 23,897 | 843 → 966 | 0 → 0 | — |

Categories that moved:
- twenty: missed: inside a committed bundle (minified or generated file): 774 → 897

**Import** — counts IMPORTS_FROM edges from JS/TS files, paired by file and line with `js-ref/imports.mjs`.

| repo | right | crg missed | crg invented | rule category |
|---|---|---|---|---|
| crm-prototype | 248 → 248 | 3 → 3 | 0 → 0 | — |
| nestjs-realworld-example-app | 146 → 146 | 0 → 0 | 0 → 0 | — |
| vue-element-admin | 177 → 177 | 2 → 2 | 0 → 0 | — |
| ghost | 34,203 → 34,201 | 321 → 323 | 0 → 0 | — |
| twenty | 202,401 → 202,400 | 73 → 74 | 0 → 0 | — |

Categories that moved:
- ghost: missed: inside a committed bundle (minified or generated file): 17 → 19
- twenty: missed: inside a committed bundle (minified or generated file): 0 → 1
- twenty: wrong target: reference limit: workspace package, no node_modules; crg maps it to the package source: 24,287 → 24,286

- Constant: unchanged from commit 13.
  Constant: the score is unchanged, but 263 rows change category (the other kind crg stores them as, or a bundle's count); see `scores-chain.json`.
- Inside the 7 minified-bundle files this commit removes every node but the File: ghost Function -334, Test -3; twenty Class -123, Function -27,128.
- Function right against crg 2.4.0: crm-prototype 206 → 227, nestjs-realworld-example-app 49 → 51, vue-element-admin 179 → 286, ghost 24,607 → 31,686, twenty 68,779 → 59,266.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- Every function the reference finds inside a bundle is now missed, so `right` falls: ghost −334, twenty −26,478 vs commit 13 (bundle missed rows: ghost 90 → 424, twenty 3,046 → 29,524). Intended by the rule; the notebooks still score bundles.
- Bundle policy (SYN-F-582) is still a decision: the notebooks still count the reference's bundle functions as missed.

## History

- 2026-11-27: added.
- 2026-11-28: the File node it keeps says why its contents are gone (`skipped_reason`); the graph is otherwise unchanged. Whole-file check on ghost (7,653 files) and twenty (40,242): no file differs except by the tag, and exactly the 7 known bundles get it (ghost 2, twenty 5).
