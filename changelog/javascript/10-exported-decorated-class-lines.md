# exported-decorated-class-lines

**What crg does wrong:** tree-sitter puts the decorators of an exported class on the export statement, so crg starts the Class, its CONTAINS edge and its INHERITS edges at the class line. Written `export @Dec() class A {}`, the decorator belongs to the class and crg starts all three at it.

**What the rule does:** starts the first form at its first decorator, as crg does for the twin. Tagged `extra["fork_rule"] = "exported-decorated-class-lines"`.

**Code:** `code_review_graph/rules/javascript/exported_decorated_classes.py`
**Tests:** `tests/test_exported_decorated_class_starts_at_its_decorator.py`

## Results

Measured 2026-11-27. Each cell is commit 10 → commit 11 (rules 1–10), scored with the lab notebooks' code; bundles are counted (SYN-F-582).

**Class** — counts JS/TS Class nodes (classes, interfaces, type aliases, enums), matched with `js-ref/classes.mjs`.

| repo | right | crg missed | crg invented | decorated exported Classes at the wrong line |
|---|---|---|---|---|
| crm-prototype | 6 → 6 | 0 → 0 | 0 → 0 | 0 → 0 |
| nestjs-realworld-example-app | 15 → 36 | 21 → 0 | 21 → 0 | 42 → 0 |
| vue-element-admin | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| ghost | 6,156 → 6,156 | 14 → 14 | 0 → 0 | 0 → 0 |
| twenty | 19,865 → 24,020 | 4,998 → 843 | 4,155 → 0 | 8,276 → 0 |

- Function, Test, Import, Constant: unchanged from commit 10.
- Class right against crg 2.4.0: crm-prototype 6 → 6, nestjs-realworld-example-app 15 → 36, vue-element-admin 0 → 0, ghost 6,156 → 6,156, twenty 19,865 → 24,020.
- Full numbers: `lab/notes/commit-staging/_proof/scores-chain.json`.

## Known limits

- Classes only: decorated methods keep crg's line (SYN-F-578, needs decision).

## History

- 2026-11-27: added.
