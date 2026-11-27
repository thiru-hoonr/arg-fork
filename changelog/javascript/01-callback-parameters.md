# callback-parameters

**What crg does wrong:** `ids.map(id => load(id))` gives a Function `id` that owns the call to
`load`. The same callback written `(id) => load(id)` gives no Function, and the call belongs to the
enclosing function.

**What the rule does:** removes the fake Function and gives its calls to the enclosing function or
file, as crg does for the twin. A call that pointed at the removed Function points at the plain name
again, and a test owner gets its TESTED_BY edge. Every edge the rule changes carries
`extra["fork_rule"] = "callback-parameters"`.

**Code:** `code_review_graph/rules/javascript/callback_parameters.py`
**Tests:** `tests/test_callback_parameter_is_not_a_function.py`

## Results

Measured 2026-11-27. Each cell is crg 2.4.0 → rule 1 (rule 1), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | callback parameters stored as Functions |
|---|---|---|---|---|
| crm-prototype | 206 → 206 | 21 → 21 | 35 → 0 | 35 → 0 |
| nestjs-realworld-example-app | 49 → 49 | 25 → 25 | 39 → 23 | 16 → 0 |
| vue-element-admin | 179 → 179 | 124 → 124 | 83 → 5 | 78 → 0 |
| ghost | 24,607 → 24,607 | 8,667 → 8,667 | 1,106 → 870 | 236 → 0 |
| twenty | 68,779 → 68,779 | 21,738 → 21,738 | 14,870 → 10,838 | 4 → 0 |

- Test, Class, Import, Constant: unchanged from crg 2.4.0.
  Constant: the score is unchanged, but 1 row changes category (the other kind crg stores them as, or a bundle's count); see `scores-chain.json`.
- Inside the 7 minified-bundle files this commit changes nodes: twenty Function -4,028. Commit 14 (minified-bundles) removes them.
- Function right against crg 2.4.0: crm-prototype 206 → 206, nestjs-realworld-example-app 49 → 49, vue-element-admin 179 → 179, ghost 24,607 → 24,607, twenty 68,779 → 68,779.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- Owner lookup in one-line minified bundles (SYN-F-582).

## History

- 2026-11-25: added.
- 2026-11-27: review fix: a parameter renamed (`unresolved_targets` → `targets`); the unchanged-shape tests now switch off this rule only, and the shapes a parent names are their own tests.
