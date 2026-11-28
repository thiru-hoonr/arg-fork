# new-expression-calls

**What crg does wrong:** crg lists tree-sitter's `new_expression` among the JavaScript call syntax, but it reads a callee's name from the call's first child, and in `new Foo()` that child is the `new` keyword, so the construction gets no CALLS edge (SYN-F-662).

**What the rule does:** writes the twin (the file with each `new` blanked out, and `()` added to `new Foo`), lets crg extract it, and adds the CALLS and TESTED_BY edges the twin has and the file lacks. crg's own reader makes them, so `new Foo()` gets exactly the edges crg gives `Foo()`: to a same-file or imported class, or the bare name for a built-in such as `Date`. A twin that does not parse cleanly adds nothing. Runs first, so the later rules move these edges as they move crg's (`_syntax.CALL_SYNTAX` now lists `new_expression`). Tagged `extra["fork_rule"] = "new-expression-calls"`.

**Code:** `code_review_graph/rules/javascript/new_expressions.py`; shared twin helpers `Edit`, `rewritten`, `twin_call_edges` in `_edges.py`
**Tests:** `tests/test_new_expression_calls_its_class.py`

## Results

Measured 2026-11-28. Each cell is commit 16 → commit 17 (rules 1–15), scored with `lab/notebooks/calls/calls-categories.ipynb`'s code against `js-ref/edges.mjs`; bundles are counted (SYN-F-582).

**Calls**: counts CALLS edges from JS/TS files, paired by file, start line and callee name; a call crg resolves under another name (an import alias, a default export) counts as right.

| repo | right | crg missed | crg invented | `new X()` missed |
|---|---|---|---|---|
| crm-prototype | 2,477 → 2,646 | 246 → 77 | 0 → 0 | 169 → 0 |
| nestjs-realworld-example-app | 335 → 358 | 27 → 4 | 0 → 0 | 23 → 0 |
| vue-element-admin | 760 → 817 | 98 → 41 | 0 → 0 | 58 → 1 |
| ghost | 424,299 → 440,837 | 61,927 → 45,389 | 4 → 4 | 16,185 → 212 |
| twenty | 647,841 → 667,108 | 193,359 → 174,092 | 2 → 2 | 19,106 → 241 |

- Only CALLS and TESTED_BY counts change; every node kind and every other edge kind is unchanged from commit 16.
- Whole-file twin check: 10,045 changed files on the 5 repos, 0 differ from crg's graph for the twin.
- Graphs: `lab/output/after-calls-base/` (commit 16) and `lab/output/after-calls-17/`.

## Known limits

- `await new Promise<T>(…)`: the twin `await Promise<T>(…)` is the call tree-sitter misreads (rule 16), so this rule alone adds no edge for it.
- Two constructions of one class on one line (`[new Set(a), new Set(b)]`) give one edge, as two calls do (crg merges same caller, callee and line; SYN-F-664).
- Speed: every file with a `new` is extracted twice. 2,000 ghost files parse in 10.98 s → 17.83 s (+3.4 ms/file); a full ghost build 61 s → 67 s.

## History

- 2026-11-28: added.
