# modified-runner-properties

**What crg does wrong:** for a callee that ends in a modifier (`only`, `skip`, …) crg names the block after the callee's first name, so `test.describe.skip('x', fn)` on line 3 is `test:x@L3`; without the modifier it is `describe:x@L3`.

**What the rule does:** gives the modified form the unmodified form's name. Tagged `extra["fork_rule"] = "modified-runner-properties"`.

**Code:** `code_review_graph/rules/javascript/runner_property_modifiers.py`
**Tests:** `tests/test_modified_runner_property_is_named_after_the_property.py`

## Results

Measured 2026-11-27. Each cell is commit 08 → commit 09 (rules 1–8), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Test** — counts JS/TS test blocks (Test nodes named `runner:description@Lnn`), matched with `js-ref/tests.mjs`.

| repo | right | crg missed | crg invented | modified runner properties misnamed |
|---|---|---|---|---|
| crm-prototype | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 4 → 4 | 0 → 0 | 0 → 0 | 0 → 0 |
| vue-element-admin | 32 → 32 | 0 → 0 | 0 → 0 | 0 → 0 |
| ghost | 38,403 → 38,404 | 29 → 28 | 252 → 251 | 2 → 0 |
| twenty | 50,266 → 50,266 | 202 → 202 | 29 → 29 | 0 → 0 |

- Function, Class, Import, Constant: unchanged from commit 08.
- Test right against crg 2.4.0: crm-prototype 0 → 0, nestjs-realworld-example-app 4 → 4, vue-element-admin 32 → 32, ghost 37,622 → 38,404, twenty 48,080 → 50,266.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- None known.

## History

- 2026-11-27: added.
