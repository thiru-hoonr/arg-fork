# test-named-functions

**What crg does wrong:** crg calls a function a test when its name matches `^Test`, `^test_` or `_test$` (Go, Java and Python conventions). No JavaScript runner finds tests by name, so a component `TestEmail` in `emails/test-email.tsx` is stored as a Test with TESTED_BY edges.

**What the rule does:** outside a test file, stores such a function as the Function it is, without TESTED_BY edges. Tagged `extra["fork_rule"] = "test-named-functions"`.

**Code:** `code_review_graph/rules/javascript/test_named_functions.py`
**Tests:** `tests/test_test_named_function_outside_test_files_is_a_function.py`

## Results

Measured 2026-11-27. Each cell is commit 09 → commit 10 (rules 1–9), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | stored as Test: the name starts with Test |
|---|---|---|---|---|
| crm-prototype | 227 → 227 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 51 → 51 | 23 → 23 | 23 → 23 | 0 → 0 |
| vue-element-admin | 286 → 286 | 17 → 17 | 5 → 5 | 0 → 0 |
| ghost | 32,016 → 32,020 | 1,258 → 1,254 | 251 → 251 | 16 → 12 |
| twenty | 85,739 → 85,744 | 4,778 → 4,773 | 1,861 → 1,861 | 12 → 7 |

- Test, Class, Import, Constant: unchanged from commit 09.
  Constant: the score is unchanged, but 6 rows change category (the other kind crg stores them as, or a bundle's count); see `scores-chain.json`.
- Function right against crg 2.4.0: crm-prototype 206 → 227, nestjs-realworld-example-app 49 → 51, vue-element-admin 179 → 286, ghost 24,607 → 32,020, twenty 68,779 → 85,744.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- In a test file a `Test…` helper stays a Test: not yet decided (SYN-F-586).

## History

- 2026-11-27: added.
