# arrow-body-names

**What crg does wrong:** crg names an unnamed arrow after its first identifier child. With the parameters in parentheses that child is the body, so `run(() => Name)` gives a Function `Name` and `(x) => x` a Function `x`. Written `() => (Name)`, the same arrow gives no Function.

**What the rule does:** removes the fake Function and gives its calls to the enclosing function or file, as crg does for the twin. Every edge it changes carries `extra["fork_rule"] = "arrow-body-names"`.

**Code:** `code_review_graph/rules/javascript/arrow_bodies.py`
**Tests:** `tests/test_arrow_body_name_is_not_a_function.py`

## Results

Measured 2026-11-27. Each cell is rule 1 → commit 03 (rules 1–2), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | arrow-body Functions |
|---|---|---|---|---|
| crm-prototype | 206 → 206 | 21 → 21 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 49 → 49 | 25 → 25 | 23 → 23 | 0 → 0 |
| vue-element-admin | 179 → 178 | 124 → 125 | 5 → 5 | 0 → 0 |
| ghost | 24,607 → 24,588 | 8,667 → 8,686 | 870 → 251 | 619 → 0 |
| twenty | 68,779 → 68,770 | 21,738 → 21,747 | 10,838 → 1,861 | 6,175 → 0 |

- Test, Class, Import, Constant: unchanged from rule 1.
  Constant: the score is unchanged, but 147 rows change category (the other kind crg stores them as, or a bundle's count); see `scores-chain.json`.
- Inside the 7 minified-bundle files this commit changes nodes: twenty Function -2,798. Commit 14 (minified-bundles) removes them.
- Function right against crg 2.4.0: crm-prototype 206 → 206, nestjs-realworld-example-app 49 → 49, vue-element-admin 179 → 178, ghost 24,607 → 24,588, twenty 68,779 → 68,770.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- `a.b = () => name` keeps its Function (SYN-F-581): the notebook lists it apart.
- On its own the rule loses a few right Functions: `{ id: () => id }` was right by luck, the Function named after the body matching the key (vue 1, ghost 19, twenty 9 → missed as object-property functions). Rule 3 stores them properly.

## History

- 2026-11-27: added.
