# use-callback-functions

**What crg does wrong:** crg looks through the wrappers it knows return a component (`memo`, `forwardRef`, …), so `const save = memo((x) => …)` is a Function `save`. `useCallback` is not among them, so `const save = useCallback((x) => …, deps)` gives no node and its calls go to the component.

**What the rule does:** gives `useCallback` the `memo` graph: a Function `save` that owns the calls in its body, while the `useCallback` call stays with the component. Tagged `extra["fork_rule"] = "use-callback-functions"`.

**Code:** `code_review_graph/rules/javascript/use_callback.py`
**Tests:** `tests/test_use_callback_function_is_a_function.py`

## Results

Measured 2026-11-27. Each cell is commit 04 → commit 05 (rules 1–4), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | useCallback Functions missed |
|---|---|---|---|---|
| crm-prototype | 227 → 227 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 51 → 51 | 23 → 23 | 23 → 23 | 0 → 0 |
| vue-element-admin | 286 → 286 | 17 → 17 | 5 → 5 | 0 → 0 |
| ghost | 31,235 → 31,741 | 2,039 → 1,533 | 251 → 251 | 506 → 0 |
| twenty | 84,654 → 85,664 | 5,863 → 4,853 | 1,861 → 1,861 | 1,010 → 0 |

- Test, Class, Import, Constant: unchanged from commit 04.
- Function right against crg 2.4.0: crm-prototype 206 → 227, nestjs-realworld-example-app 49 → 51, vue-element-admin 179 → 286, ghost 24,607 → 31,741, twenty 68,779 → 85,664.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- Only a function written in place and named by a declared variable, outside a test body, as crg does for `memo`: `save = useCallback(fn)` and `{ onSave: useCallback(fn) }` stay as they are.

## History

- 2026-11-27: added.
