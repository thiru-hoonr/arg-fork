# new-expression-receiver-types

**What crg does wrong:** crg reads a receiver's class only from a type annotation. A variable made with `new` has none, so a call on it is bound by name alone: AMBIGUOUS when two classes crg can see have the method, unbound when the class is not found by name (SYN-F-672, category G1 of SYN-F-666):

```ts
import { MaxLimit } from './limits';   // MaxLimit has check()
import { Other } from './other';       // so does Other
const limit = new MaxLimit();
limit.check();   // crg: CALLS check, AMBIGUOUS      fork: CALLS limits.ts::MaxLimit.check
```

**What the rule does:** in TypeScript and TSX files, for each `const`/`let`/`var x = new X(…)` with no type written and `X` a plain name that is not a default import, it reads the twin: the file with `: X` written after the variable's name, the type TypeScript gives it. The twin is read through crg and the fork rules that run before this one. Each CALLS edge the twin binds to a node (and the TESTED_BY a test writes back from it) replaces the file's edge with the same caller, line, receiver and method, `extra` included (`receiver_type`, `receiver_resolution`). Only call edges are taken: the annotation also gives the twin REFERENCES edges to the type, which the file does not have, and where the twin leaves a call unbound the file's edge is kept. Runs after every rule that adds or moves CALLS edges or resolves imports, before global-builtin-receivers. Tagged `extra["fork_rule"] = "new-expression-receiver-types"`.

A class brought in by a default import is skipped: given `import RedisCache from './AdapterCacheRedis'` as a type, crg looks for a class `RedisCache` in that file, so even the twin binds to no node, while crg's name match had bound it right (ghost lost 47 right bindings before this guard).

`_edges.py`: `_twin_through_earlier_rules` is renamed `twin_through_earlier_rules`, now shared by referenced-tsconfig-aliases and this rule.

**Code:** `code_review_graph/rules/javascript/new_expression_receivers.py`
**Tests:** `tests/test_call_on_a_new_expression_variable_binds_to_its_class.py`

## Results

Measured 2026-11-29. Each cell is rules 1–20 (`lab/output/after-globals/`) → rules 1–21 (`lab/output/after-newvars/`), scored with `lab/notebooks/targets/calls-targets-globals.ipynb` and `calls-targets-newvars.ipynb` against scip-typescript.

| repo | right | missed | missed, among candidates | wrong |
|---|---|---|---|---|
| ghost | 97,351 → 98,316 | 4,516 → 3,653 | 1,890 → 1,793 | 182 → 177 |
| twenty | 179,931 → 179,994 | 2,337 → 2,330 | 434 → 378 | 131 → 131 |

- New right bindings: ghost 965 (863 missed, 97 ambiguous, 5 wrong), twenty 63. No right binding is lost.
- Right bindings that only change tier, INFERRED → EXTRACTED (now bound through the type, not a name guess): ghost 638, twenty 473.
- 'Compiler unsure' calls (not judgeable) that change: ghost 63, twenty 81; 3 ghost and 4 twenty of them go from bound to UNRESOLVED.
- crm-prototype, nestjs-realworld-example-app, vue-element-admin: no change.
- Whole-file twin check: 392 changed files (5,249 edges), 0 differ from the twin apart from the twin's REFERENCES on the annotated lines; 251 call edges the twin leaves unbound with a `receiver_type` are kept as crg made them.

## Known limits

- JavaScript: no annotations, so no twin.
- `new ns.X()`, destructuring (`const { a } = new X()`), and classes brought in by a default import are left alone.
- crg keys a typed call by line, receiver and method: two variables of one name made from different classes, used on one line, take one binding (as in the twin).
- Category G2–G4 (methods on an imported object of functions, `require`d modules, values of other types) are not touched.
- Speed: the twin is read through every earlier fork rule. 2,000 ghost files parse in 35.67 s → 43.89 s (+4.11 ms/file, best of 3); a file with no call on such a variable pays only one query.

## History

- 2026-11-29: added.
