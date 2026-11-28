# type-argument-calls

**What crg does wrong:** tree-sitter-typescript misreads two shapes of call with type arguments, and crg finds no callee name in what it reads, so the call gets no CALLS edge (SYN-F-663):

- after a prefix operator (`await`, `!`, `-`, `+`, `~`, `typeof`, `void`, `delete`), `await q<T>(1)` is read as `(await q)<T>(1)`;
- on a tagged template, `` styled.div<T>`…` `` is read as a parse error (an invented `!`).

**What the rule does:** writes the twin (each misread call put in parentheses after its operators, `await (q<T>(1))`, and each misread template put in parentheses, `` styled.div<T>(`…`) ``, which keeps the type), lets crg extract it, and adds the CALLS and TESTED_BY edges the twin has and the file lacks. TypeScript and TSX only. `_syntax.call_site` now steps over the operators, so the later rules move these edges as they move crg's. Tagged `extra["fork_rule"] = "type-argument-calls"`.

**Code:** `code_review_graph/rules/javascript/type_argument_calls.py`
**Tests:** `tests/test_type_argument_call_after_an_operator_is_a_call.py`

## Results

Measured 2026-11-28. Each cell is commit 17 → commit 18 (rules 1–16), scored as for rule 15.

**Calls**

| repo | right | crg missed | crg invented | type-argument calls missed |
|---|---|---|---|---|
| crm-prototype | 2,646 → 2,646 | 77 → 77 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 358 → 358 | 4 → 4 | 0 → 0 | 0 → 0 |
| vue-element-admin | 817 → 817 | 41 → 41 | 0 → 0 | 0 → 0 |
| ghost | 440,837 → 440,934 | 45,389 → 45,292 | 4 → 4 | 147 → 51 |
| twenty | 667,108 → 668,963 | 174,092 → 172,237 | 2 → 2 | 1,923 → 68 |

- Only CALLS and TESTED_BY counts change; every node kind and every other edge kind is unchanged from commit 17.
- Calls right against crg 2.4.0: crm-prototype 2,477 → 2,646, nestjs-realworld-example-app 335 → 358, vue-element-admin 762 → 817, ghost 425,060 → 440,934; twenty 714,919 → 668,963 (commit 13 drops bundle contents on purpose).
- Graphs: `lab/output/after-calls-17/` (commit 17) and `lab/output/after-calls/`.

## Known limits

- `` styled.div<P>`…` `` with a plain name as the type parses as two comparisons (`styled.div < P > `…``), with no error; no syntax tells it from a real comparison, so it is left as crg reads it.
- Whole-file twin check: 4 of 1,148 changed files differ from their twin (twenty integration specs). In the twin the parentheses make crg drop a later call of the same chain (`.getOne()`); the rule keeps it, as crg reads it in the original.
- Some misses remain, such as `await importOriginal<typeof import('x')>()`; not yet looked into.

## History

- 2026-11-28: added.
