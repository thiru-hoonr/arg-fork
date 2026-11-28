# private-class-members

**What crg does wrong:** crg reads a method's name from a list of name types without `private_property_identifier`, so `class Store { #load() { return fetchIt(); } }` gives no node and the call goes to the file. Written `load() {…}`, the same method is a Function `load` of `Store` that owns the call.

**What the rule does:** gives the private member that graph, named `#load` as the TypeScript compiler names it: methods (static, async, generator, getter, setter) and, in TypeScript, fields whose value is a function. Tagged `extra["fork_rule"] = "private-class-members"`.

**Code:** `code_review_graph/rules/javascript/private_members.py`
**Tests:** `tests/test_private_class_member_is_a_function.py`

## Results

Measured 2026-11-27. Each cell is commit 05 → commit 06 (rules 1–5), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Function** — counts JS/TS Function nodes, matched by file, name and line with the reference parser.

| repo | right | crg missed | crg invented | private members missed |
|---|---|---|---|---|
| crm-prototype | 227 → 227 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 51 → 51 | 23 → 23 | 23 → 23 | 0 → 0 |
| vue-element-admin | 286 → 286 | 17 → 17 | 5 → 5 | 0 → 0 |
| ghost | 31,741 → 32,016 | 1,533 → 1,258 | 251 → 251 | 277 → 2 |
| twenty | 85,664 → 85,739 | 4,853 → 4,778 | 1,861 → 1,861 | 25 → 0 |

- Test, Class, Import, Constant: unchanged from commit 05.
  Constant: the score is unchanged, but 19 rows change category (the other kind crg stores them as, or a bundle's count); see `scores-chain.json`.
- Inside the 7 minified-bundle files this commit changes nodes: twenty Function +50. Commit 14 (minified-bundles) removes them.
- Function right against crg 2.4.0: crm-prototype 206 → 227, nestjs-realworld-example-app 49 → 51, vue-element-admin 179 → 286, ghost 24,607 → 32,016, twenty 68,779 → 85,739.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- A `.js` class field function stays unstored, private or not, as crg does for the public field.

## History

- 2026-11-27: added.
