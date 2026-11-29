# referenced-tsconfig-aliases

**What crg does wrong:** a solution-style `tsconfig.json` (`"files": []` and `references`) holds no files and no `paths`; the compiler gives each file the options of the referenced project whose `include` covers it. crg reads only the nearest config, so an import through that project's aliases keeps the raw specifier, and every call to a name it imports stays unbound (SYN-F-606):

```ts
// admin/tsconfig.json:      {"files": [], "references": [{"path": "./tsconfig.app.json"}]}
// admin/tsconfig.app.json:  {"compilerOptions": {"paths": {"@/*": ["./src/*"]}}, "include": ["src"]}
import { reloadAdmin } from '@/auth/reload';  // crg: IMPORTS_FROM '@/auth/reload'   fork: src/auth/reload.ts
reloadAdmin();                                // crg: CALLS reloadAdmin            fork: src/auth/reload.ts::reloadAdmin
```

**What the rule does:** when the file's nearest config is a solution, it finds the first referenced config that lists or includes the file (and does not exclude it), maps each specifier crg left unresolved through that config's `paths` with crg's own alias matcher (anchored at `baseUrl` when set), and reads the twin: the file with each such specifier written as the relative path to the file it maps to. Every edge the twin records differently takes the twin's version: the import, every use of a name it brings in, the TESTED_BY a test writes back from that name, and the `extra` crg records once a call resolves. Runs after every rule that adds IMPORTS_FROM edges and before declaration-file-imports. Tagged `extra["fork_rule"] = "referenced-tsconfig-aliases"`.

`_edges.py` gains `retarget_imports`, moved out of declaration-file-imports and shared by both rules. It reads the twin through crg and then the fork rules that run before the calling rule, and matches the twin's edges to the file's by what they record (rule tag aside), because an earlier rule can add, move or reorder an edge in the twin. This also fixes declaration-file-imports for TESTED_BY edges and for calls a fork rule added or moved (new case `test_call.test.ts`). `rules/__init__.py` lists the crg internals the rule uses: `_tsconfig_resolver._parse_tsconfig`, `_strip_jsonc_comments`, `_match_and_probe`, `tsconfig_resolver._TSCONFIG_NAMES`.

**Code:** `code_review_graph/rules/javascript/referenced_tsconfig_aliases.py`
**Tests:** `tests/test_alias_from_a_referenced_tsconfig_resolves.py`

## Results

Measured 2026-11-29. Each cell is commit 20 (rules 1–18, `lab/output/after-imports/`) → rules 1–19 (`lab/output/after-aliases/`), scored with `lab/notebooks/targets/calls-targets-full.ipynb` and `calls-targets-aliases.ipynb` against scip-typescript.

**CALLS targets, ghost** (bound edges: right / not right)

| tier | right | not right | % right |
|---|---|---|---|
| EXTRACTED | 78,075 → 86,086 | 172 → 172 | 99.8 → 99.8 |
| INFERRED | 7,539 → 11,265 | 427 → 420 | 94.6 → 96.4 |

| ghost | before → after |
|---|---|
| missed (unbound, compiler reaches a crg node) | 16,594 → 4,516 |
| missed, answer among crg's candidates | 1,546 → 1,890 |
| wrong | 201 → 182 |
| bound, compiler says outside the repo | 398 → 410 |
| `@/` imports left unresolved | 2,037 → 78 |
| `@test-utils/` imports left unresolved | 249 → 3 |

- crm-prototype, nestjs-realworld-example-app, vue-element-admin and twenty: no solution-style config; no edge changes.
- Edges changed on ghost: 9,555 CALLS, 7,029 TESTED_BY, 2,205 IMPORTS_FROM, 1,705 REFERENCES. No node or edge count changes.
- +344 'among candidates': calls such as `membersScreen.viewNameInput()` that had no candidate now have several same-named ones (receiver type needed). +12 'outside': `Promise.resolve()` now bound by crg's `bare_call_target` to a repo `resolve`. Neither is this rule's mistake.
- Whole-file twin check: 899 changed files (rule 19) and 28 (rule 18), 0 differ from the twin; the rule raised on no file.

## Known limits

- A file with a parse error is left as crg parsed it: the 81 alias imports still unresolved on ghost are all in 24 such files.
- A reference that names a directory, and `extends` in the solution config itself, are not followed; neither occurs in the five repos.
- Speed: the twin is read through every earlier fork rule. 2,000 ghost files, 1,653 of them in `apps/admin`, parse in 25.19 s → 37.42 s (+6.1 ms/file, best of 3). Files with no unresolved import, or none an alias maps, pay nothing.

## History

- 2026-11-29: added.
