# repeated-module-loads

**What crg does wrong:** crg keeps one IMPORTS_FROM edge per module for `require()` and `import()` calls (SYN-F-596). A second load of a module the file already loads adds nothing, and a load that runs earlier than the first moves that edge to its own line, so an `import type` on line 1 loses its edge to a `require` on line 2:

```ts
import type { a } from './m';   // crg: no edge      fork: IMPORTS_FROM m.js, line 1, type_only
const y = require('./m');       // crg: IMPORTS_FROM m.js, line 2 (moved here from line 1)
```

Two `import` statements of one module already keep two edges.

**What the rule does:** the twin of each load is the file with that load alone: every other load of the same module written as `require(0)` (which loads nothing) or blanked when it is an `import` statement. The rule reads one twin per round, with the n-th load of every repeated module kept, and adds the IMPORTS_FROM edges crg gives the kept loads. It reads twins only for files that load a module more than once, at least once by a call. Tagged `extra["fork_rule"] = "repeated-module-loads"`.

`_edges.py` gains `twin_edges` (crg's edges for a twin, None when the twin has a parse error), now shared with `twin_call_edges`, and `file_path` is public. Five crg tests pinned the single merged edge and are updated, each with a comment naming this rule: `test_commonjs_imports.py::test_static_require_resolves_relative_file_and_deduplicates`, and four in `test_import_cycles.py::TestParserMarksImportsThatDoNotRunAtLoad`. The cycle finder combines every edge between two files (type-only skipped, at load if any edge runs at load), so its verdicts are unchanged.

**Code:** `code_review_graph/rules/javascript/repeated_loads.py`
**Tests:** `tests/test_each_load_of_a_module_keeps_its_edge.py`

## Results

Measured 2026-11-29. Each cell is commit 18 → commit 19 (rules 1–17), scored with `lab/notebooks/imports/import-categories-*.ipynb` against `js-ref/imports.mjs`.

**Import**: counts IMPORTS_FROM edges from JS/TS files, paired by file and line.

| repo | right | crg missed | crg invented | repeated loads missed |
|---|---|---|---|---|
| crm-prototype | 248 → 251 | 3 → 0 | 0 → 0 | 3 → 0 |
| nestjs-realworld-example-app | 146 → 146 | 0 → 0 | 0 → 0 | 0 → 0 |
| vue-element-admin | 177 → 179 | 2 → 0 | 0 → 0 | 2 → 0 |
| ghost | 34,201 → 34,443 | 321 → 79 | 0 → 0 | 320 → 78 |
| twenty | 202,400 → 202,453 | 73 → 20 | 0 → 0 | 73 → 20 |

- Only IMPORTS_FROM counts change; every node kind and every other edge kind is unchanged from commit 18.
- Whole-file twin check: 193 changed files on the 5 repos, 0 differ from the union of their one-load twins.
- Graphs: `lab/output/after-calls/` (commit 18) and `lab/output/after-imports-17/`.

## Known limits

- Two loads of one module on one line (`const csso: typeof import('csso') = require('csso');`) keep one edge: crg's store keeps one edge per line (SYN-F-664, by design). ghost 60, twenty 3.
- A file with a parse error is left as crg parsed it; there crg often never reads the second load (`importOriginal<typeof import('x')>` in `.tsx`). ghost 18, twenty 17.
- Speed: only files that load a module twice, once by a call, read twins. 2,000 ghost files parse in 20.94 s → 22.07 s (+0.57 ms/file, best of 3).

## History

- 2026-11-29: added.
