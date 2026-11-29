# declaration-file-imports

**What crg does wrong:** crg resolves a JavaScript or TypeScript module by trying the source extensions (`.ts`, `.tsx`, `.js` …), never `.d.ts`, so when only the declaration file exists the import keeps the raw specifier as its target, and so does every use of a name it imports (SYN-F-598):

```ts
import type { Card } from '../types.js';   // crg: IMPORTS_FROM '../types.js'   fork: src/types.d.ts
const c: Card = {};                         // crg: REFERENCES Card            fork: src/types.d.ts::Card
```

**What the rule does:** the twin names the declaration file (`'../types.d.ts'`, `'@/gen/doc.d.ts'`), which crg resolves as an exact file. For each import crg left unresolved, the rule tries the declaration specifiers in the compiler's order (`./x.js` → `./x.d.ts`, `.mjs` → `.d.mts`, `.cjs` → `.d.cts`; `./x` → `./x.d.ts`, then `./x/index.d.ts`) with crg's own resolver, so aliases resolve as crg resolves any alias. It then reads the twin and gives every edge the target crg gives it there; the imports other fork rules add (`export … from`, `import x = require()`) get their declaration file directly. An import crg already resolved is left alone: crg then found the source file beside the declaration, the file that runs. Runs after every rule that adds IMPORTS_FROM edges. Tagged `extra["fork_rule"] = "declaration-file-imports"`.

**Code:** `code_review_graph/rules/javascript/declaration_imports.py`
**Tests:** `tests/test_import_of_a_declaration_file_reaches_it.py`

## Results

Measured 2026-11-29. Each cell is commit 19 → commit 20 (rules 1–18), scored as for rule 17. The rule changes targets, not edges, so the column that moves is the resolution score: imports the compiler resolves to a file in the repo, and how many of those crg points at the same file.

**Import resolution**

| repo | crg resolved to a file | crg got right | declaration-only target missed |
|---|---|---|---|
| crm-prototype | 184 → 184 | 184 → 184 | 0 → 0 |
| nestjs-realworld-example-app | 72 → 72 | 72 → 72 | 0 → 0 |
| vue-element-admin | 63 → 63 | 63 → 63 | 0 → 0 |
| ghost | 16,278 → 16,304 | 15,856 → 15,882 | 26 → 0 |
| twenty | 141,928 → 141,930 | 141,656 → 141,658 | 2 → 0 |

- No node or edge count changes. Edges changed: ghost 26 IMPORTS_FROM and 31 REFERENCES (names imported from `kg-default-cards/src/types.d.ts`), twenty 2 IMPORTS_FROM.
- Import right against crg 2.4.0: crm-prototype 248 → 251, nestjs-realworld-example-app 141 → 146, vue-element-admin 168 → 179, ghost 33,341 → 34,443, twenty 199,459 → 202,453.
- Whole-file twin check: 27 changed files on the 5 repos, 0 differ from crg's graph for the twin.
- Graphs: `lab/output/after-imports-17/` (commit 19) and `lab/output/after-imports/`.

## Known limits

- A module with both a source file and a declaration keeps crg's source file (ghost 422, twenty 272); the compiler picks the declaration. Scored as a reference limit, not changed.
- Speed: only files with an import crg left unresolved are looked up, and only files with a declaration-only import read a twin. 2,000 ghost files parse in 22.07 s → 22.41 s (+0.17 ms/file, best of 3).

## History

- 2026-11-29: added.
