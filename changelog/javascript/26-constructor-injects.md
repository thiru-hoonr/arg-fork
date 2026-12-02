# constructor-injects

**What crg does wrong:** crg makes INJECTS edges for Java only. A TypeScript constructor parameter property such as `constructor(private readonly users: UserService)` is an injected dependency (team decision #1, 2026-11-27), but crg records it only as a REFERENCES edge from the constructor to the type.

**What the rule does:** gives each parameter property (`private`, `public`, `protected`, `readonly` or `override`) of a decorated class an INJECTS edge in the shape of crg's Java one for an `@Autowired` constructor parameter: from crg's Class node, on the parameter's line, with `injection_type: "constructor"` and `field_name`. The target is the target of the REFERENCES edge crg already writes for the parameter's type name: `file::Name` for a class, interface, type alias or enum in the repo, and the bare name for a package type. For `Repository<User>` that is `Repository`. A type crg writes no REFERENCES edge for (`string`, `Partial<T>`, `T | null`, `T[]`) gives no edge, unless an `@Inject(X)` names something crg does. The first `@Inject…` decorator goes in `extra` as `inject_decorator` and `inject_token` (`@InjectRepository(User)` gives `InjectRepository` / `User`). A class with no decorator gets no edge. Tagged `extra["fork_rule"] = "constructor-injects"`. Approved by Thiru on 2026-11-28 (finding SYN-F-658).

**Code:** `code_review_graph/rules/javascript/constructor_injects.py`
**Tests:** `tests/test_parameter_property_injects_its_type.py`

## Results

Measured 2026-12-02 on the 5 repos. Each cell is before → after this commit: rules 1–24 (`fork-rule-javascript` at `ca0bf93`) → rules 1–24 and 26 (rule 25, `comments`, is on `fork/comments-rules` and makes no INJECTS edge). Graphs: `lab/output/injects-rule26-before` → `lab/output/injects-rule26-after`. Scored with `lab/notebooks/injects/injects-categories-rule26-before.ipynb` and `injects-categories-rule26-after.ipynb` against `js-ref/injects.mjs`, which uses the TypeScript type checker.

**INJECTS**: one row per constructor parameter property. "Expected" means a decorated class whose parameter's type, or `@Inject(X)`, has a REFERENCES target in crg.

| repo | parameter properties | expected | right | missed | invented | no edge, as the rule asks |
|---|---|---|---|---|---|---|
| crm-prototype | 0 | 0 | 0 → 0 | 0 → 0 | 0 → 0 | 0 |
| nestjs-realworld-example-app | 14 | 14 | 0 → 14 | 14 → 0 | 0 → 0 | 0 |
| vue-element-admin | 0 | 0 | 0 → 0 | 0 → 0 | 0 → 0 | 0 |
| ghost | 1 | 0 | 0 → 0 | 0 → 0 | 0 → 0 | 1 (undecorated test fake) |
| twenty | 6,344 | 6,166 | 0 → 6,166 | 6,166 → 0 | 0 → 0 | 178 (168 undecorated, 10 primitive/union/array/function) |

- Every other node and edge count is unchanged from rules 1–24, in all 5 repos.
- No INJECTS edge is made anywhere other than a parameter property.

## Known limits

- A class expression (`const A = class { constructor(private x: T) {} }`) and an anonymous `export default class` have no crg Class node, so they get no edge (4 class expressions in twenty).
- `@Inject(TOKEN)` with a constant token is recorded in `extra` but never becomes a target. crg writes no REFERENCES for all-uppercase names.

## History

- 2026-11-28: added, as javascript rule 16 on rules 1–14.
- 2026-12-02: rebuilt on `fork-rule-javascript` with rules 1–24, so it is javascript rule 26; it still runs just before `minified-bundles`. Numbers measured again: unchanged.
