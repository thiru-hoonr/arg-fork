# runner-named-methods

**What crg does wrong:** In a test file crg stores every call whose callee ends in a runner's name as a test block: `if (/a/.test(s))` on line 2 becomes a Test `test@L2`, which takes the calls in its arguments and gives no CALLS edge for `test`. Written `/a/.exec(s)`, the same call is a plain call.

**What the rule does:** makes a runner-named method on anything but a runner give the plain call's graph. A method on a runner (`test.describe`, `test.only.describe`) stays a block. Tagged `extra["fork_rule"] = "runner-named-methods"`.

**Code:** `code_review_graph/rules/javascript/runner_named_methods.py`
**Tests:** `tests/test_method_named_like_a_runner_is_a_call.py`

## Results

Measured 2026-11-27. Each cell is commit 07 → commit 08 (rules 1–7), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Test** — counts JS/TS test blocks (Test nodes named `runner:description@Lnn`), matched with `js-ref/tests.mjs`.

| repo | right | crg missed | crg invented | runner-named method blocks |
|---|---|---|---|---|
| crm-prototype | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 4 → 4 | 0 → 0 | 0 → 0 | 0 → 0 |
| vue-element-admin | 32 → 32 | 0 → 0 | 0 → 0 | 0 → 0 |
| ghost | 38,403 → 38,403 | 29 → 29 | 391 → 252 | 131 → 0 |
| twenty | 50,266 → 50,266 | 202 → 202 | 68 → 29 | 39 → 0 |

- Function, Class, Import, Constant: unchanged from commit 07.
- Inside the 7 minified-bundle files this commit changes nodes: ghost Test -8. Commit 14 (minified-bundles) removes them.
- Those 8 ghost Test nodes are among the runner-named blocks this commit removes.
- Test right against crg 2.4.0: crm-prototype 0 → 0, nestjs-realworld-example-app 4 → 4, vue-element-admin 32 → 32, ghost 37,622 → 38,403, twenty 48,080 → 50,266.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- None known.

## History

- 2026-11-27: added.
