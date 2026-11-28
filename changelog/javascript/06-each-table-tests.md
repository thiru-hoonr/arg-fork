# each-table-tests

**What crg does wrong:** crg stores the inner call `it.each(table)` as a test block `it@L4` that spans only the table, and gives the calls in `fn` to the block around it. Written `it([table], 'name', fn)`, the same test is one block `it:name@L4` spanning the whole call and owning the calls in `fn`.

**What the rule does:** stores the each form as that outer block. It runs first in `RULES`: the Function rules find the block around a callback by the lines it spans. Tagged `extra["fork_rule"] = "each-table-tests"`.

**Code:** `code_review_graph/rules/javascript/each_tables.py`
**Tests:** `tests/test_each_table_test_block_is_the_outer_call.py`

## Results

Measured 2026-11-27. Each cell is commit 06 → commit 07 (rules 1–6), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Test** — counts JS/TS test blocks (Test nodes named `runner:description@Lnn`), matched with `js-ref/tests.mjs`.

| repo | right | crg missed | crg invented | each-table blocks wrong |
|---|---|---|---|---|
| crm-prototype | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 4 → 4 | 0 → 0 | 0 → 0 | 0 → 0 |
| vue-element-admin | 32 → 32 | 0 → 0 | 0 → 0 | 0 → 0 |
| ghost | 37,622 → 38,403 | 810 → 29 | 1,172 → 391 | 1,574 → 12 |
| twenty | 48,080 → 50,266 | 2,388 → 202 | 2,254 → 68 | 4,545 → 173 |

- Function, Class, Import, Constant: unchanged from commit 06.
- Test right against crg 2.4.0: crm-prototype 0 → 0, nestjs-realworld-example-app 4 → 4, vue-element-admin 32 → 32, ghost 37,622 → 38,403, twenty 48,080 → 50,266.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- The reference also counts an inner `it.each(cases.map(fn))` call when a function sits inside the table; those rows stay missed.

## History

- 2026-11-27: added.
