# file-level-constants

**What crg does wrong:** crg keeps a file-level `const` only when its value is a function or a `require`; `export const MAX = 10` leaves no node.

**What the rule does:** stores each `const` declared directly in a file as a Constant (a kind crg 2.4.0 lacks), with the identity, lines and CONTAINS edge crg gives a function `const`; one Constant per bound name. Spec: `lab/notes/2026-11-25-constants-spec.md`.

**Code:** `code_review_graph/rules/javascript/file_constants.py`
**Tests:** `tests/test_file_level_const_is_a_constant.py`

## Results

Measured 2026-11-27. Each cell is commit 14 → commit 15 (rules 1–14), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Constant** — counts Constant nodes vs the reference's bindings outside bundles and other kinds (`js-ref/constants.mjs`).

| repo | right | crg missed | crg invented | file-level constants stored |
|---|---|---|---|---|
| crm-prototype | 0 → 42 | 42 → 0 | 0 → 0 | 0 → 42 |
| nestjs-realworld-example-app | 0 → 1 | 42 → 41 | 0 → 0 | 0 → 1 |
| vue-element-admin | 0 → 69 | 72 → 3 | 0 → 0 | 0 → 69 |
| ghost | 0 → 9,725 | 12,383 → 2,658 | 0 → 0 | 0 → 9,725 |
| twenty | 0 → 38,776 | 47,315 → 8,539 | 0 → 0 | 0 → 38,776 |

- Function, Test, Class, Import: unchanged from commit 14.
- Constant right against crg 2.4.0: crm-prototype 0 → 42, nestjs-realworld-example-app 0 → 1, vue-element-admin 0 → 69, ghost 0 → 9,725, twenty 0 → 38,776.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- `let`, `var`, consts inside functions, blocks or namespaces, `declare const` and `.d.ts` stay as crg makes them.
- Scored with `constant-categories.ipynb`: right/expected count every binding the reference finds outside bundles and other kinds, including class-level (`static readonly`), namespace and ambient ones the rule leaves out by design (nestjs: 41 of its 42 are class-level). The last column is the rule's own scope, file-level `const`.

## History

- 2026-11-27: added.
