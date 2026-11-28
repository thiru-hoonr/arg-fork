# arrow-body-names

**What crg does wrong:** crg names an unnamed arrow after its first identifier child. With the parameters in parentheses that child is the body, so `run(() => Name)` gives a Function `Name` and `(x) => x` a Function `x`. An assignment does the same inside a function or to a plain name: `query.clone = () => query` gives a Function `query`. Written `() => (Name)`, the same arrow gives no Function.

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

## Results of the assignment fix

Measured 2026-11-28 with all 14 rules, before → after the fix, Function nodes, scored with the lab notebooks' code (the scorer the tables above use).

| repo | right | crg missed | crg invented | arrow-body names in assignments |
|---|---|---|---|---|
| crm-prototype | 227 → 227 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 51 → 51 | 23 → 23 | 23 → 23 | 0 → 0 |
| vue-element-admin | 286 → 286 | 17 → 17 | 5 → 5 | 0 → 0 |
| ghost | 31,686 → 31,686 | 1,588 → 1,588 | 251 → 248 | 3 → 0 |
| twenty | 59,266 → 59,266 | 31,251 → 31,251 | 1,211 → 1,200 | 11 → 0 |

- Removed: ghost `accepted`, `query` ×2; twenty `generator` ×4, `queryRunner` ×2, `rect`, `runner`, `HOVERED_BLOCK_RECT`, `DEFAULT_AGENT_RESULT`, `baseFetch` — 13 of the 14 in test files. Only their CONTAINS edges go; they had no calls.
- Two real Constants in twenty get back the plain name the phantom took: `DEFAULT_AGENT_RESULT`, `HOVERED_BLOCK_RECT` (were `…:S<hash>`).
- At the top of a file `a.b = () => name` was already right (`a.b`); the rule leaves it.
- Whole-file twin check: 14 files with 24 such arrows in the five repos, 0 differ from their parenthesised twin.

## Known limits

- On its own the rule loses a few right Functions: `{ id: () => id }` was right by luck, the Function named after the body matching the key (vue 1, ghost 19, twenty 9 → missed as object-property functions). Rule 3 stores them properly.

## History

- 2026-11-27: added.
- 2026-11-28: also assignments inside a function or to a plain name (`q.clone = () => q`), formerly SYN-F-581.
