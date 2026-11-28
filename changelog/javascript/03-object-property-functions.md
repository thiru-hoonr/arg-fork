# object-property-functions

**What crg does wrong:** crg stores `{ size(state) { … } }` as a Function `size` that owns the calls in its body. Written `{ size: (state) => … }` or `{ size: function (state) { … } }`, the same function gives no node and its calls belong to the enclosing function or file.

**What the rule does:** stores the property form as the shorthand's Function, with its calls. Every node and edge it adds or changes carries `extra["fork_rule"] = "object-property-functions"`.

**Code:** `code_review_graph/rules/javascript/object_properties.py`
**Tests:** `tests/test_object_property_function_is_a_function.py`

## Results

Measured 2026-11-27. Each cell is commit 03 → commit 04 (rules 1–3), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | object-property Functions missed |
|---|---|---|---|---|
| crm-prototype | 206 → 227 | 21 → 0 | 0 → 0 | 21 → 0 |
| nestjs-realworld-example-app | 49 → 51 | 25 → 23 | 23 → 23 | 2 → 0 |
| vue-element-admin | 178 → 286 | 125 → 17 | 5 → 5 | 108 → 0 |
| ghost | 24,588 → 31,235 | 8,686 → 2,039 | 251 → 251 | 6,550 → 49 |
| twenty | 68,770 → 84,654 | 21,747 → 5,863 | 1,861 → 1,861 | 10,711 → 26 |

- Test, Class, Import, Constant: unchanged from commit 03.
  Constant: the score is unchanged, but 4 rows change category (the other kind crg stores them as, or a bundle's count); see `scores-chain.json`.
- Inside the 7 minified-bundle files this commit changes nodes: ghost Function +146; twenty Function +5,486. Commit 14 (minified-bundles) removes them.
- In twenty, 287 Storybook `beforeEach:` / `afterEach:` properties become Functions that crg's test-file rule then stores as Test nodes: the Function category "stored as a Test node: a runner name" goes 0 → 287, and those 287 count in crg missed (SYN-F-587).
- Function right against crg 2.4.0: crm-prototype 206 → 227, nestjs-realworld-example-app 49 → 51, vue-element-admin 179 → 286, ghost 24,607 → 31,235, twenty 68,779 → 84,654.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- Quoted keys (`'a-b': () => …`) and values in parentheses or a cast stay as crg makes them (SYN-F-559).

## History

- 2026-11-27: added.
