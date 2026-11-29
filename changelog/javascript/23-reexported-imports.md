# reexported-imports

**What crg does wrong:** a barrel file can pass on a name it imports with a plain export. crg follows `export * from` and `export { X } from`, but not this, so every call that reaches the name through the barrel binds to nothing: `new X()`, calls on a variable typed `X`, and calls to a re-exported function (SYN-F-674 part a, category B1 of SYN-F-666):

```ts
// utils/e2e.ts
import { MockedApi } from './mocked-api';
export { MockedApi };

// actions.test.ts
import { MockedApi } from '../utils/e2e';
let mockedApi: MockedApi;
mockedApi.addComment();   // crg: CALLS addComment, UNRESOLVED      fork: CALLS mocked-api.ts::MockedApi.addComment
```

**What the rule does:** for each name a file imports with `import { … }`, it reads the file crg resolves the import to. If that barrel exports the name with `export { X }` (or `export { X as Y }`), `X` is a named import of the barrel's, and the file that import resolves to declares `X` at its top (a class, function or variable), it reads the twin: the calling file with the name taken out of its import (with the comma after it) and imported from that file in an import added after the file's last import, on the same line, so no line moves. Each call the twin binds to a node, and the TESTED_BY a test writes back from it, takes the twin's binding and `extra`. Only call edges: the file imports the barrel, so its IMPORTS_FROM edge stays, and the REFERENCES of type uses are not taken. Each barrel is parsed with its own grammar (JSX, or a `<T>x` cast, misleads the others). Runs after inherited-field-types. Tagged `extra["fork_rule"] = "reexported-imports"`.

Shared code: `_syntax.py` gains `walk`, `import_specifiers`, `import_statement`, `local_name`, `import_module` and `named_import`, and `_edges.py` gains `relative_module`, moved out of inherited-field-types. `with_twin_call_bindings` now also matches a call with no receiver (`f()`, `new X()`), keyed by the empty receiver.

**Code:** `code_review_graph/rules/javascript/reexported_imports.py`
**Tests:** `tests/test_call_on_a_class_a_barrel_imports_and_exports_binds.py`

## Results

Measured 2026-11-29. Each cell is rules 1–22 (`lab/output/after-inherited/`) → rules 1–23 (`lab/output/after-reexports/`), scored with `lab/notebooks/targets/calls-targets-inherited.ipynb` and `calls-targets-reexports.ipynb` against scip-typescript.

| repo | right | missed | missed, among candidates | wrong | EXTRACTED right / not right | INFERRED right / not right |
|---|---|---|---|---|---|---|
| crm-prototype | 497 → 497 | 2 → 2 | 3 → 3 | 0 → 0 | 495 / 0 → 495 / 0 | 2 / 0 → 2 / 0 |
| nestjs-realworld-example-app | 40 → 40 | 0 → 0 | 0 → 0 | 0 → 0 | 40 / 0 → 40 / 0 | — |
| vue-element-admin | 110 → 110 | 0 → 0 | 0 → 0 | 0 → 0 | 107 / 1 → 107 / 1 | 3 / 0 → 3 / 0 |
| ghost | 98,316 → 98,531 | 3,653 → 3,291 | 1,794 → 1,941 | 177 → 177 | 87,592 / 171 → 87,807 / 171 | 10,724 / 248 → 10,724 / 248 |
| twenty | 181,210 → 181,229 | 1,117 → 1,098 | 375 → 375 | 131 → 131 | 178,847 / 108 → 178,866 / 108 | 2,363 / 709 → 2,363 / 709 |

- No right binding is lost. ghost: 215 missed → right; twenty: 19 missed → right.
- ghost: 147 `mockedApi.addComment()` calls go from missed (no candidate) to 'missed, among candidates': the twin binds them to `mocked-api.ts::MockedApi.addComment`, but that file also has a route handler `addComment` (line 403) inside the class that crg names the same, so the store makes the call AMBIGUOUS between the two. That is category D (SYN-F-670), not this rule.
- A few 'compiler unsure' / 'not indexed' calls flip between bound and unbound in both directions, the same build-to-build noise as for rules 21 and 22.
- Whole-file twin check: 23 changed files (740 edges), no node or call edge differs from the twin; in 6 files the REFERENCES of type uses differ (the file's point at the barrel, the twin's at the origin), which the rule leaves by design.

## Known limits

- A barrel of a barrel (the name passed on twice) is left alone: the first barrel's source is not the file that declares it.
- A name the origin only re-exports itself (`export * from` inside the origin) is left alone.
- Default imports and namespace imports of a barrel are not followed.
- The REFERENCES edges of type uses (`let m: MockedApi`) keep crg's target in the barrel.
- Speed: 2,000 ghost files parse in 45.36 s → 50.90 s (+2.77 ms/file, best of 3); each named import's module is resolved and its file parsed.

## History

- 2026-11-29: added.
